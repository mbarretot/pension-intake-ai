"""Lambda entry points: fn-tramites-api, fn-procesamiento-ia, fn-revision, fn-cierre-tramite."""

from __future__ import annotations

import base64
import json
import logging

from tramites.adapters.aws import parse_sqs_body
from tramites.bootstrap import service
from tramites.domain import TramiteError, TramiteNoEncontrado

log = logging.getLogger()
log.setLevel(logging.INFO)


def _resp(data, status: int = 200) -> dict:
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(data, ensure_ascii=False, default=str)}


def _body(event) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    return json.loads(raw)


def _safe(fn):
    def wrapper(event, context):
        try:
            return fn(event, context)
        except TramiteNoEncontrado as exc:
            return _resp({"error": str(exc)}, 404)
        except (TramiteError, ValueError, KeyError) as exc:
            return _resp({"error": str(exc)}, 400)
    return wrapper


def _analista(event) -> str:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    return claims.get("email") or claims.get("username") or ""


# ---- fn-tramites-api (step 4): POST /tramites ----
@_safe
def tramites_api(event, context):
    body = _body(event)
    t = service().registrar(solicitante=body["solicitante"], email=body["email"],
                            nombre_archivo=body.get("documento_nombre", "documento.txt"),
                            contenido=base64.b64decode(body["documento_base64"]),
                            content_type=body.get("content_type", "text/plain"))
    return _resp({"id": t.id, "estado": t.estado}, 202)


# ---- fn-revision (step 10): /revision/* ----
@_safe
def revision(event, context):
    route = event.get("routeKey", "")
    params = event.get("pathParameters") or {}
    svc = service()
    if route == "GET /revision/pendientes":
        return _resp([t.vista_resumida() for t in svc.pendientes()])
    if route == "GET /revision/buscar":
        return _resp(svc.buscar((event.get("queryStringParameters") or {}).get("q", "")))
    if route == "GET /revision/{id}":
        return _resp(svc.obtener(params["id"]).to_dict())
    if route == "POST /revision/{id}/decision":
        body = _body(event)
        t = svc.registrar_decision(params["id"], body["decision"], body.get("comentario", ""),
                                   _analista(event) or body.get("analista", ""))
        return _resp({"id": t.id, "estado": t.estado}, 202)
    return _resp({"error": f"unknown route {route}"}, 404)


def _sqs(event, action):
    """Partial batch response: only failed messages return to the queue (then DLQ)."""
    failures = []
    for record in event.get("Records", []):
        try:
            action(parse_sqs_body(record["body"]))
        except Exception:
            log.exception("failed message %s", record.get("messageId"))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}


# ---- fn-procesamiento-ia (steps 6-9): SQS sqs-ingesta ----
def procesamiento_ia(event, context):
    return _sqs(event, lambda m: log.info("procesado %s", service().procesar(m["key"]).id))


# ---- fn-cierre-tramite (steps 11-12): SQS subscribed to SNS sns-decision ----
def cierre_tramite(event, context):
    return _sqs(event, lambda m: log.info("cerrado %s", service().cerrar(m["id"]).id))
