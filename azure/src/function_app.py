"""Azure Functions (Python v2 model). One Function App hosts the four logical functions
of the diagram: fn-tramites-api, fn-procesamiento-ia, fn-revision and fn-cierre-tramite.
"""

from __future__ import annotations

import json
import logging

import azure.functions as func

from tramites import api
from tramites.adapters.azure import parse_queue_message
from tramites.bootstrap import service

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
QUEUE_CONN = "TRAMITES_STORAGE"


def _http(handler):
    """Runs a shared api handler and maps expected errors to HTTP status codes."""
    try:
        data, status = handler()
    except Exception as exc:
        status = api.error_status(exc)
        if status is None:
            raise
        data = {"error": str(exc)}
    return func.HttpResponse(json.dumps(data, ensure_ascii=False, default=str), status_code=status,
                             mimetype="application/json")


# ---- fn-tramites-api (step 4) ----
@app.function_name("fn-tramites-api")
@app.route(route="tramites", methods=["POST"])
def tramites_api(req: func.HttpRequest) -> func.HttpResponse:
    return _http(lambda: (api.registrar(service(), req.get_json()), 202))


# ---- fn-procesamiento-ia (steps 6-9) ----
@app.function_name("fn-procesamiento-ia")
@app.queue_trigger(arg_name="msg", queue_name="ingesta", connection=QUEUE_CONN)
def procesamiento_ia(msg: func.QueueMessage) -> None:
    tramite = service().procesar(parse_queue_message(msg.get_body().decode())["key"])
    logging.info("tramite %s -> %s (%s)", tramite.id, tramite.estado, tramite.tipo)


# ---- fn-revision (step 10) ----
# Literal routes are declared before {id}; the length(12) constraint keeps {id} from
# shadowing revision/pendientes and revision/buscar in the Functions host.
@app.function_name("fn-revision-pendientes")
@app.route(route="revision/pendientes", methods=["GET"])
def revision_pendientes(req: func.HttpRequest) -> func.HttpResponse:
    return _http(lambda: (api.pendientes(service()), 200))


@app.function_name("fn-revision-buscar")
@app.route(route="revision/buscar", methods=["GET"])
def revision_buscar(req: func.HttpRequest) -> func.HttpResponse:
    return _http(lambda: (api.buscar(service(), req.params.get("q", "")), 200))


@app.function_name("fn-revision-detalle")
@app.route(route="revision/{id:length(12)}", methods=["GET"])
def revision_detalle(req: func.HttpRequest) -> func.HttpResponse:
    return _http(lambda: (api.detalle(service(), req.route_params["id"]), 200))


@app.function_name("fn-revision-decision")
@app.route(route="revision/{id:length(12)}/decision", methods=["POST"])
def revision_decision(req: func.HttpRequest) -> func.HttpResponse:
    return _http(lambda: (api.decidir(service(), req.route_params["id"], req.get_json()), 202))


# ---- fn-cierre-tramite (steps 11-12) ----
@app.function_name("fn-cierre-tramite")
@app.queue_trigger(arg_name="msg", queue_name="decisiones", connection=QUEUE_CONN)
def cierre_tramite(msg: func.QueueMessage) -> None:
    tramite = service().cerrar(parse_queue_message(msg.get_body().decode())["id"])
    logging.info("tramite %s -> %s", tramite.id, tramite.estado)
