import os

from dotenv import load_dotenv

# Carga .env en local. En Azure Functions las variables vienen de
# Application Settings, así que load_dotenv() no encuentra archivo y no falla.
load_dotenv()


class Config:
    """Configuración de la Function. Reutiliza las mismas variables
    BLOB_*_HISTORICOCLIENTE que ya existen en el .env de DaliLM-Backend,
    para no duplicar credenciales."""

    # --- Storage: parquet base madre de clientes (solo lectura) ---
    HISTORICO_ACCOUNT_NAME = os.getenv("BLOB_ACCOUNT_NAME_HISTORICOCLIENTE")
    HISTORICO_CONTAINER = os.getenv("BLOB_CONTAINER_NAME_HISTORICOCLIENTE")
    HISTORICO_BLOB_PATH = os.getenv("BLOB_PATH_HISTORICOCLIENTE")
    HISTORICO_SAS_TOKEN = os.getenv("BLOB_SAS_TOKEN_HISTORICOCLIENTE")

    # --- Cache en memoria del índice de clientes ---
    # TTL en segundos tras el cual se vuelve a descargar el parquet.
    # Por defecto 6 horas (el snapshot "MasReciente" se actualiza a diario).
    CACHE_TTL_SECONDS = int(os.getenv("CLIENTES_CACHE_TTL_SECONDS", "21600"))

    # Concurrencia de descarga del blob (bloques en paralelo).
    BLOB_DOWNLOAD_CONCURRENCY = int(os.getenv("BLOB_DOWNLOAD_CONCURRENCY", "4"))

    @classmethod
    def validate_storage(cls) -> None:
        faltantes = [
            nombre
            for nombre, valor in (
                ("BLOB_ACCOUNT_NAME_HISTORICOCLIENTE", cls.HISTORICO_ACCOUNT_NAME),
                ("BLOB_CONTAINER_NAME_HISTORICOCLIENTE", cls.HISTORICO_CONTAINER),
                ("BLOB_PATH_HISTORICOCLIENTE", cls.HISTORICO_BLOB_PATH),
                ("BLOB_SAS_TOKEN_HISTORICOCLIENTE", cls.HISTORICO_SAS_TOKEN),
            )
            if not valor
        ]
        if faltantes:
            raise RuntimeError(
                "Faltan variables de entorno para acceder al parquet de clientes: "
                + ", ".join(faltantes)
            )
