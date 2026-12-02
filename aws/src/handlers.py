"""Lambda entry points: fn-tramites-api, fn-procesamiento-ia, fn-revision, fn-cierre-tramite."""

from __future__ import annotations

import base64
import json
import logging

from tramites import api
from tramites.adapters.aws import parse_sqs_body
from tramites.bootstrap import service

log = logging.getLogger()
log.setLevel(logging.INFO)


def _body(event) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode()
    return json.loads(raw)


def _analista(event) -> str:
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    return claims.get("email") or claims.get("username") or ""


def _route(event):
    """Dispatches an HTTP API v2 route to the shared api layer; returns (data, status)."""
    route = event.get("routeKey", "")
    tid = (event.get("pathParameters") or {}).get("id", "")
    svc = service()
    if route == "POST /tramites":
        return api.registrar(svc, _body(event)), 202
    if route == "GET /revision/pendientes":
        return api.pendientes(svc), 200
    if route == "GET /revision/buscar":
        return api.buscar(svc, (event.get("queryStringParameters") or {}).get("q", "")), 200
    if route == "GET /revision/{id}":
        return api.detalle(svc, tid), 200
    if route == "POST /revision/{id}/decision":
        return api.decidir(svc, tid, _body(event), _analista(event)), 202
    return {"error": f"unknown route {route}"}, 404


def _http(event, context):
    try:
        data, status = _route(event)
    except Exception as exc:
        status = api.error_status(exc)
        if status is None:
            raise
        data = {"error": str(exc)}
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(data, ensure_ascii=False, default=str)}


# ---- fn-tramites-api (step 4) and fn-revision (step 10): same dispatcher, separate Lambdas ----
tramites_api = _http
revision = _http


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
