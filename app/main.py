import logging
from typing import List

from fastapi import APIRouter, FastAPI
from fastapi.responses import JSONResponse

from app.client_lookup import index
from app.models import DocumentoResultado, ValidarClientesRequest

logger = logging.getLogger("validar_cliente")

app = FastAPI(
    title="Validar Cliente Skandia",
    version="1.0.0",
    description=(
        "Recibe una lista de documentos y valida, contra el parquet de la base "
        "madre de clientes, si cada (TipoDocum, NroDocum) es o no cliente de Skandia."
    ),
)

# Las rutas se montan bajo /api porque el host de Azure Functions reenvía a
# FastAPI el path completo (incluyendo el routePrefix "api").
router = APIRouter(prefix="/api")


@router.post("/validar_clientes", response_model=List[DocumentoResultado])
def validar_clientes(payload: ValidarClientesRequest) -> List[DocumentoResultado]:
    """Valida cada documento contra el índice de clientes.

    Preserva el orden y los duplicados exactamente como llegan en la entrada.
    """
    resultados: List[DocumentoResultado] = []
    for doc in payload.documentos:
        es_cliente = index.contains(doc.TipoDocum, doc.NroDocum)
        resultados.append(
            DocumentoResultado(
                NroDocum=doc.NroDocum,
                TipoDocum=doc.TipoDocum,
                es_cliente=es_cliente,
            )
        )
    return resultados


@router.get("/health")
def health() -> JSONResponse:
    """Estado del servicio y del índice en memoria (no fuerza la carga)."""
    return JSONResponse({"status": "ok", "index": index.stats()})


@router.post("/warmup")
def warmup() -> JSONResponse:
    """Fuerza la carga/refresco del índice. Útil para precalentar tras un
    despliegue o cold start y evitar que la primera request real pague la descarga."""
    index.ensure_loaded(force=True)
    return JSONResponse({"status": "warmed", "index": index.stats()})


app.include_router(router)
