"""Smoke test offline: no toca el blob real.

Construye un parquet sintético en memoria, parchea la descarga y verifica
la normalización, el matcheo por par (TipoDocum, NroDocum) y el endpoint.

Ejecutar:  python tests/smoke_test.py
"""

import io
import os
import sys

import pandas as pd

# Permite importar el paquete `app` al correr desde la raíz del proyecto.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import client_lookup
from app.main import validar_clientes
from app.models import ValidarClientesRequest


def _fake_parquet_bytes(nro_as_int: bool = False) -> bytes:
    # TipoDocum en minúscula/mayúscula mezclado y NroDocum con espacios,
    # para probar la normalización.
    df = pd.DataFrame(
        {
            "TipoDocum": ["c", "C", "e", "C"],
            "NroDocum": ["73833451", "987654321", "555555555", " 100200300 "],
        }
    )
    if nro_as_int:
        # Caso: el parquet real guarda NroDocum como entero.
        df = pd.DataFrame(
            {
                "TipoDocum": ["c", "C", "e", "C"],
                "NroDocum": pd.array([73833451, 987654321, 555555555, 100200300], dtype="int64"),
            }
        )
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue()


def _run_scenario(nro_as_int: bool) -> None:
    # Parchea la descarga para no ir al Storage real y resetea el índice.
    client_lookup._download_parquet_bytes = lambda: _fake_parquet_bytes(nro_as_int)  # type: ignore
    client_lookup.index._loaded_at = 0.0
    client_lookup.index._docs = set()

    payload = ValidarClientesRequest(
        documentos=[
            {"NroDocum": "73833451", "TipoDocum": "C"},   # existe -> True
            {"NroDocum": 73833451, "TipoDocum": "C"},       # número en JSON -> True
            {"NroDocum": "987654321", "TipoDocum": "C"},    # existe -> True
            {"NroDocum": "987654321", "TipoDocum": "E"},    # tipo distinto -> False
            {"NroDocum": "555555555", "TipoDocum": "E"},    # existe -> True
            {"NroDocum": "555555555", "TipoDocum": "C"},    # tipo distinto -> False
            {"NroDocum": "100200300", "TipoDocum": "c"},    # existe (minúscula/espacios) -> True
            {"NroDocum": "000000", "TipoDocum": "C"},       # no existe -> False
        ]
    )

    resultados = validar_clientes(payload)
    got = [r.es_cliente for r in resultados]
    expected = [True, True, True, False, True, False, True, False]

    label = "NroDocum int64" if nro_as_int else "NroDocum string"
    print(f"--- Escenario: {label} ---")
    for r in resultados:
        print(f"  {r.TipoDocum} {r.NroDocum:>12} -> {r.es_cliente}")

    assert got == expected, f"FALLO [{label}]: esperado {expected}, obtenido {got}"
    # Preserva orden y cantidad (incluye duplicados de entrada).
    assert len(resultados) == len(payload.documentos)


def main() -> int:
    _run_scenario(nro_as_int=False)
    _run_scenario(nro_as_int=True)
    print("\nOK: todos los casos pasaron en ambos escenarios.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
