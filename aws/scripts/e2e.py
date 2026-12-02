"""End-to-end smoke test over HTTP: submit -> AI processing -> analyst decision -> closure.

Identical in both clouds. Set API_BASE plus the credential the entry point expects:
  Azure local:   API_BASE=http://localhost:7071/api
  Azure (APIM):  API_BASE=<apim_api_base> APIM_KEY=<subscription key>
  AWS local:     API_BASE="http://localhost:4566/restapis/<api_id>/$default/_user_request_"
  AWS (Cognito): API_BASE=<api_base> API_TOKEN=<Cognito IdToken>
"""

import base64
import json
import os
import sys
import time
import urllib.request

BASE = os.environ["API_BASE"].rstrip("/")
APIM_KEY = os.getenv("APIM_KEY", "")    # Azure API Management subscription key
FUNC_KEY = os.getenv("API_KEY", "")     # Azure function key (direct call, bypassing APIM)
TOKEN = os.getenv("API_TOKEN", "")      # AWS Cognito JWT
AUTH = ({"Ocp-Apim-Subscription-Key": APIM_KEY} if APIM_KEY else {}) | \
       ({"x-functions-key": FUNC_KEY} if FUNC_KEY else {}) | \
       ({"Authorization": f"Bearer {TOKEN}"} if TOKEN else {})
POLL_SECONDS = 6 if APIM_KEY else 2     # APIM rate-limit is 20 calls/min


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}/{path}", data=data, method=method,
                                 headers={"Content-Type": "application/json", **AUTH})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read() or "null")


def wait_for(tid, estado, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        t = call("GET", f"revision/{tid}")
        if t["estado"] == estado:
            return t
        time.sleep(POLL_SECONDS)
    sys.exit(f"timeout waiting for {tid} -> {estado} (last: {t['estado']})")


texto = ("Señores AFP: yo, Ana Pérez con DNI 45678912, solicito mi jubilación anticipada "
         "por desempleo. Adjunto mis datos. Fecha: 01/12/2026.")
alta = call("POST", "tramites", {
    "solicitante": "Ana Pérez", "email": os.getenv("TEST_EMAIL", "ana@example.com"),
    "documento_nombre": "solicitud.txt", "content_type": "text/plain",
    "documento_base64": base64.b64encode(texto.encode()).decode(),
})
tid = alta["id"]
print(f"1) registrado {tid}: {alta['estado']}")

t = wait_for(tid, "EN_REVISION")
print(f"2) procesado por IA: tipo={t['tipo']} entidades={t['entidades']}\n   resumen={t['resumen'][:120]}")

pend = [p["id"] for p in call("GET", "revision/pendientes")]
assert tid in pend, "tramite should be pending review"
hits = call("GET", "revision/buscar?q=jubilacion%20anticipada")
print(f"3) pendientes={len(pend)}  busqueda top={hits[0]['id'] if hits else None}")

call("POST", f"revision/{tid}/decision", {"decision": "APROBADO", "comentario": "Conforme", "analista": "e2e"})
t = wait_for(tid, "CERRADO")
print(f"4) cerrado: {[h['estado'] for h in t['historial']]}")
print("E2E OK")
