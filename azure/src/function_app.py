"""Azure Functions (Python v2 model). One Function App hosts the four logical functions
of the diagram: fn-tramites-api, fn-procesamiento-ia, fn-revision and fn-cierre-tramite.
"""

from __future__ import annotations

import base64
import json
import logging

import azure.functions as func

from tramites.adapters.azure import parse_queue_message
from tramites.bootstrap import service
from tramites.domain import TramiteError, TramiteNoEncontrado

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)
QUEUE_CONN = "TRAMITES_STORAGE"


def _json(data, status: int = 200) -> func.HttpResponse:
    return func.HttpResponse(json.dumps(data, ensure_ascii=False, default=str), status_code=status,
                             mimetype="application/json")


def _handle(fn):
    try:
        return fn()
    except TramiteNoEncontrado as exc:
        return _json({"error": str(exc)}, 404)
    except (TramiteError, ValueError, KeyError) as exc:
        return _json({"error": str(exc)}, 400)


# ---- fn-tramites-api (step 4) ----
@app.function_name("fn-tramites-api")
@app.route(route="tramites", methods=["POST"])
def tramites_api(req: func.HttpRequest) -> func.HttpResponse:
    def run():
        body = req.get_json()
        tramite = service().registrar(
            solicitante=body["solicitante"], email=body["email"],
            nombre_archivo=body.get("documento_nombre", "documento.txt"),
            contenido=base64.b64decode(body["documento_base64"]),
            content_type=body.get("content_type", "text/plain"))
        return _json({"id": tramite.id, "estado": tramite.estado}, 202)
    return _handle(run)


# ---- fn-procesamiento-ia (steps 6-9) ----
@app.function_name("fn-procesamiento-ia")
@app.queue_trigger(arg_name="msg", queue_name="ingesta", connection=QUEUE_CONN)
def procesamiento_ia(msg: func.QueueMessage) -> None:
    data = parse_queue_message(msg.get_body().decode())
    tramite = service().procesar(data["key"])
    logging.info("tramite %s -> %s (%s)", tramite.id, tramite.estado, tramite.tipo)


# ---- fn-revision (step 10) ----
@app.function_name("fn-revision-pendientes")
@app.route(route="revision/pendientes", methods=["GET"])
def revision_pendientes(req: func.HttpRequest) -> func.HttpResponse:
    return _handle(lambda: _json([t.vista_resumida() for t in service().pendientes()]))


@app.function_name("fn-revision-buscar")
@app.route(route="revision/buscar", methods=["GET"])
def revision_buscar(req: func.HttpRequest) -> func.HttpResponse:
    return _handle(lambda: _json(service().buscar(req.params.get("q", ""))))


@app.function_name("fn-revision-detalle")
# length(12) constraint: stops {id} from shadowing revision/pendientes and revision/buscar in the Functions host
@app.route(route="revision/{id:length(12)}", methods=["GET"])
def revision_detalle(req: func.HttpRequest) -> func.HttpResponse:
    return _handle(lambda: _json(service().obtener(req.route_params["id"]).to_dict()))


@app.function_name("fn-revision-decision")
@app.route(route="revision/{id:length(12)}/decision", methods=["POST"])
def revision_decision(req: func.HttpRequest) -> func.HttpResponse:
    def run():
        body = req.get_json()
        t = service().registrar_decision(req.route_params["id"], body["decision"],
                                         body.get("comentario", ""), body.get("analista", ""))
        return _json({"id": t.id, "estado": t.estado}, 202)
    return _handle(run)


# ---- fn-cierre-tramite (steps 11-12) ----
@app.function_name("fn-cierre-tramite")
@app.queue_trigger(arg_name="msg", queue_name="decisiones", connection=QUEUE_CONN)
def cierre_tramite(msg: func.QueueMessage) -> None:
    data = parse_queue_message(msg.get_body().decode())
    tramite = service().cerrar(data["id"])
    logging.info("tramite %s -> %s", tramite.id, tramite.estado)
