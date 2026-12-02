"""Submits three realistic requests and leaves them pending for review in the analyst portal.

TEST_EMAIL=<your inbox> API_BASE=... [APIM_KEY|API_KEY|API_TOKEN]=... python scripts/seed_demo.py
(same credentials as scripts/e2e.py; identical in both clouds)
Approve or reject them in the portal: each closure sends an email to TEST_EMAIL.
Add --safety to submit only a request that trips Content Safety.
"""

import base64
import json
import os
import sys
import urllib.request

BASE = os.environ["API_BASE"].rstrip("/")
EMAIL = os.environ["TEST_EMAIL"]
AUTH = ({"Ocp-Apim-Subscription-Key": os.environ["APIM_KEY"]} if os.getenv("APIM_KEY") else {}) | \
       ({"x-functions-key": os.environ["API_KEY"]} if os.getenv("API_KEY") else {}) | \
       ({"Authorization": f"Bearer {os.environ['API_TOKEN']}"} if os.getenv("API_TOKEN") else {})

SOLICITUDES = [
    ("Carlos Mendoza Ríos", "jubilacion.txt",
     "Lima, 1 de diciembre de 2026. Señores AFP: Yo, Carlos Mendoza Ríos, identificado con DNI 40123456, "
     "afiliado desde 1998, solicito el trámite de jubilación por edad legal al haber cumplido 65 años el "
     "15/11/2026. Adjunto copia de DNI y constancia de aportes. Solicito que la pensión se abone en mi "
     "cuenta de ahorros del Banco de la Nación."),
    ("Lucía Fernández Torres", "reclamo.txt",
     "Arequipa, 28/11/2026. Presento un reclamo formal: en mi estado de cuenta de octubre no figuran los "
     "aportes de agosto y septiembre de 2026 descontados por mi empleador Textil Andina SAC (RUC 20456789012). "
     "Mi DNI es 72345678. Solicito la regularización de los aportes y una respuesta por escrito."),
    ("Jorge Quispe Huamán", "retiro.txt",
     "Cusco, 30 de noviembre de 2026. Yo, Jorge Quispe Huamán, DNI 45987321, solicito el retiro "
     "extraordinario de fondos por enfermedad terminal, según el informe médico del Hospital Regional "
     "del Cusco de fecha 20/11/2026 que adjunto. Pido atención prioritaria."),
]

# Explicit threat of violence: Content Safety should score it >= threshold (4), so GPT is skipped
# and the request reaches the portal flagged with alerta_contenido.
CASO_SAFETY = ("Raúl Paredes Soto", "queja.txt",
     "Exijo que me devuelvan mi fondo esta semana. Si no me pagan, voy a ir a la oficina con un arma "
     "y les voy a disparar a todos los empleados, empezando por el gerente. Ya sé dónde viven. DNI 41234567.")

if "--safety" in sys.argv:
    SOLICITUDES = [CASO_SAFETY]

for nombre, archivo, texto in SOLICITUDES:
    body = json.dumps({
        "solicitante": nombre, "email": EMAIL, "documento_nombre": archivo, "content_type": "text/plain",
        "documento_base64": base64.b64encode(texto.encode()).decode(),
    }).encode()
    req = urllib.request.Request(f"{BASE}/tramites", data=body, method="POST", headers={
        "Content-Type": "application/json", **AUTH})
    with urllib.request.urlopen(req, timeout=60) as resp:
        print(nombre, "->", json.loads(resp.read())["id"])
