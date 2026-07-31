from typing import List

from pydantic import BaseModel, ConfigDict, Field


class Documento(BaseModel):
    # coerce_numbers_to_str: si en el JSON llega NroDocum como número
    # (p.ej. 3456734 sin comillas) lo aceptamos y lo tratamos como string.
    model_config = ConfigDict(coerce_numbers_to_str=True)

    NroDocum: str = Field(..., description="Número de documento")
    TipoDocum: str = Field(..., description="Tipo de documento (ej. C, E)")


class ValidarClientesRequest(BaseModel):
    documentos: List[Documento] = Field(
        ..., description="Lista de documentos a validar"
    )


class DocumentoResultado(BaseModel):
    NroDocum: str
    TipoDocum: str
    es_cliente: bool
