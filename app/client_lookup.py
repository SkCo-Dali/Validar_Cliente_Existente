"""Carga el parquet de la base madre de clientes a un índice en memoria
y resuelve si un (TipoDocum, NroDocum) corresponde o no a un cliente.

Diseño:
- Se descarga el blob una sola vez y se construye un set de claves
  normalizadas (TipoDocum, NroDocum). Los lookups son O(1).
- El índice se refresca cuando expira el TTL (Config.CACHE_TTL_SECONDS).
- La carga está protegida con un lock para que, ante varias requests
  concurrentes con el índice frío, solo una descargue el parquet.
"""

import io
import logging
import threading
import time
from typing import Optional, Tuple

import pandas as pd
from azure.storage.blob import BlobClient

from app.config import Config

logger = logging.getLogger("validar_cliente.lookup")

# Solo estas dos columnas se leen del parquet.
_COLUMNS = ["TipoDocum", "NroDocum"]

Key = Tuple[str, str]


def _norm_nro(value) -> Optional[str]:
    """Normaliza el número de documento a string comparable.
    Maneja floats (12345.0 -> '12345'), enteros y strings con espacios."""
    if value is None:
        return None
    if isinstance(value, float):
        if pd.isna(value):
            return None
        if value.is_integer():
            value = int(value)
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return None
    # Por si un número entero viajó como '12345.0'
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s


def _norm_tipo(value) -> str:
    if value is None:
        return ""
    return str(value).strip().upper()


def _norm_key(tipo, nro) -> Optional[Key]:
    n = _norm_nro(nro)
    if n is None:
        return None
    return (_norm_tipo(tipo), n)


def _download_parquet_bytes() -> bytes:
    Config.validate_storage()
    account_url = f"https://{Config.HISTORICO_ACCOUNT_NAME}.blob.core.windows.net"
    blob_client = BlobClient(
        account_url=account_url,
        container_name=Config.HISTORICO_CONTAINER,
        blob_name=Config.HISTORICO_BLOB_PATH,
        credential=Config.HISTORICO_SAS_TOKEN,
    )
    logger.info(
        "Descargando parquet %s/%s",
        Config.HISTORICO_CONTAINER,
        Config.HISTORICO_BLOB_PATH,
    )
    stream = blob_client.download_blob(max_concurrency=Config.BLOB_DOWNLOAD_CONCURRENCY)
    return stream.readall()


class ClienteIndex:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._docs: set[Key] = set()
        self._loaded_at: float = 0.0
        self._row_count: int = 0

    def _is_fresh(self) -> bool:
        return bool(self._docs) and (time.time() - self._loaded_at) < Config.CACHE_TTL_SECONDS

    def ensure_loaded(self, force: bool = False) -> None:
        if not force and self._is_fresh():
            return
        with self._lock:
            # Doble verificación: otra request pudo cargarlo mientras esperábamos el lock.
            if not force and self._is_fresh():
                return
            self._load()

    def _load(self) -> None:
        t0 = time.time()
        raw = _download_parquet_bytes()
        df = pd.read_parquet(io.BytesIO(raw), columns=_COLUMNS)

        docs: set[Key] = set()
        for tipo, nro in zip(df["TipoDocum"].to_numpy(), df["NroDocum"].to_numpy()):
            key = _norm_key(tipo, nro)
            if key is not None:
                docs.add(key)

        self._docs = docs
        self._row_count = int(len(df))
        self._loaded_at = time.time()
        logger.info(
            "Índice de clientes cargado: %s filas, %s claves únicas en %.1fs",
            self._row_count,
            len(docs),
            time.time() - t0,
        )

    def contains(self, tipo, nro) -> bool:
        self.ensure_loaded()
        key = _norm_key(tipo, nro)
        if key is None:
            return False
        return key in self._docs

    def stats(self) -> dict:
        fresh = self._is_fresh()
        return {
            "loaded": bool(self._docs),
            "fresh": fresh,
            "unique_keys": len(self._docs),
            "row_count": self._row_count,
            "loaded_at_epoch": self._loaded_at,
            "ttl_seconds": Config.CACHE_TTL_SECONDS,
        }


# Instancia única compartida por el proceso de la Function.
index = ClienteIndex()
