"""End-to-end smoke test over HTTP: submit -> AI processing -> analyst decision -> closure.

Local:  python scripts/e2e.py
Cloud (via APIM):     API_BASE=<apim_api_base> APIM_KEY=<subscription key> python scripts/e2e.py
Cloud (direct func):  API_BASE=https://<func>.azurewebsites.net/api API_KEY=<function key> python scripts/e2e.py
"""

import base64
import json
import os
import sys
import time
import urllib.request

BASE = os.getenv("API_BASE", "http://localhost:7071/api").rstrip("/")
KEY = os.getenv("API_KEY", "")
APIM_KEY = os.getenv("APIM_KEY", "")


def call(method, path, body=None):
    url = f"{BASE}/{path}" + (f"{'&' if '?' in path else '?'}code={KEY}" if KEY else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json",
                                          **({"Ocp-Apim-Subscription-Key": APIM_KEY} if APIM_KEY else {})})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read() or "null")


def wait_for(tid, estado, timeout=120):
    deadline = time.time() + timeout
    while time.time() < deadline:
        t = call("GET", f"revision/{tid}")
        if t["estado"] == estado:
            return t
        time.sleep(6 if APIM_KEY else 2)  # APIM rate-limit is 20 calls/min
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
