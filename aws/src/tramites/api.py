"""HTTP application layer shared by Azure Functions and AWS Lambda.

Entry points only translate their platform request into a JSON body plus path params,
then call these functions, so both clouds expose the exact same contract.
"""

from __future__ import annotations

import base64
from typing import Any

from .domain import TramiteError, TramiteNoEncontrado, TramitesService


def registrar(svc: TramitesService, body: dict[str, Any]) -> dict[str, str]:
    t = svc.registrar(solicitante=body["solicitante"], email=body["email"],
                      nombre_archivo=body.get("documento_nombre", "documento.txt"),
                      contenido=base64.b64decode(body["documento_base64"]),
                      content_type=body.get("content_type", "text/plain"))
    return {"id": t.id, "estado": t.estado}


def pendientes(svc: TramitesService) -> list[dict[str, Any]]:
    return [t.vista_resumida() for t in svc.pendientes()]


def detalle(svc: TramitesService, tid: str) -> dict[str, Any]:
    return svc.obtener(tid).to_dict()


def buscar(svc: TramitesService, q: str) -> list[dict[str, Any]]:
    return svc.buscar(q)


def decidir(svc: TramitesService, tid: str, body: dict[str, Any], analista: str = "") -> dict[str, str]:
    """The authenticated identity (JWT / Static Web Apps) wins over any analista sent in the body."""
    t = svc.registrar_decision(tid, body["decision"], body.get("comentario", ""),
                               analista or body.get("analista", ""))
    return {"id": t.id, "estado": t.estado}


def error_status(exc: Exception) -> int | None:
    """HTTP status for expected errors; None means unexpected (let the platform log a 500)."""
    if isinstance(exc, TramiteNoEncontrado):
        return 404
    if isinstance(exc, (TramiteError, ValueError, KeyError)):
        return 400
    return None
