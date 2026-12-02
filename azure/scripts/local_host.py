"""Minimal local Functions host for the Floci emulator (no Core Tools needed).

It reads the bindings registered in ``function_app.py`` and:
  * serves every httpTrigger under http://localhost:7071/api/<route>
  * polls every queueTrigger queue on the emulator and invokes the function
  * serves the analyst portal at http://localhost:7071/

Usage:  python scripts/local_host.py      (env comes from src/local.settings.json or the example)
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
settings_file = SRC / "local.settings.json"
if not settings_file.exists():
    settings_file = SRC / "local.settings.example.json"
for k, v in json.loads(settings_file.read_text())["Values"].items():
    os.environ.setdefault(k, v)
sys.path.insert(0, str(SRC))

import azure.functions as func  # noqa: E402
from azure.storage.queue import QueueClient  # noqa: E402

import function_app  # noqa: E402

HTTP_ROUTES: list[tuple[re.Pattern, list[str], object]] = []
QUEUE_FUNCS: list[tuple[str, object]] = []

for fn in function_app.app.get_functions():
    trigger = fn.get_bindings()[0]
    user_fn = fn.get_user_function()
    if trigger.type == "httpTrigger":
        pattern = re.sub(r"\{(\w+)(?::[^}]*)?\}", r"(?P<\1>[^/]+)", trigger.route)  # ignores constraints like :length(12)
        methods = [str(m.value if hasattr(m, "value") else m).upper() for m in (trigger.methods or ["GET", "POST"])]
        HTTP_ROUTES.append((re.compile(f"^/api/{pattern}$"), methods, user_fn))
    elif trigger.type == "queueTrigger":
        QUEUE_FUNCS.append((trigger.queue_name, user_fn))

# Literal routes first so "revision/pendientes" wins over "revision/{id}".
HTTP_ROUTES.sort(key=lambda r: r[0].pattern.count("(?P"))


class Handler(BaseHTTPRequestHandler):
    def _dispatch(self, method: str) -> None:
        url = urlparse(self.path)
        if method == "GET" and not url.path.startswith("/api/"):
            return self._static(url.path)
        for regex, methods, user_fn in HTTP_ROUTES:
            m = regex.match(url.path)
            if m and method in methods:
                length = int(self.headers.get("Content-Length") or 0)
                req = func.HttpRequest(method=method, url=self.path, headers=dict(self.headers),
                                       params={k: v[0] for k, v in parse_qs(url.query).items()},
                                       route_params=m.groupdict(), body=self.rfile.read(length))
                resp = user_fn(req)
                self.send_response(resp.status_code)
                self.send_header("Content-Type", resp.mimetype or "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(resp.get_body())
                return
        self.send_error(404)

    def _static(self, path: str) -> None:
        file = ROOT / "portal" / ("index.html" if path in ("/", "") else path.lstrip("/"))
        if not file.is_file():
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8" if file.suffix == ".html" else "application/json")
        self.end_headers()
        self.wfile.write(file.read_bytes())

    def do_GET(self):  # noqa: N802
        self._dispatch("GET")

    def do_POST(self):  # noqa: N802
        self._dispatch("POST")

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        for h, v in (("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Headers", "*"),
                     ("Access-Control-Allow-Methods", "GET,POST,OPTIONS")):
            self.send_header(h, v)
        self.end_headers()


def poll(queue_name: str, user_fn) -> None:
    client = QueueClient.from_connection_string(os.environ["TRAMITES_STORAGE"], queue_name)
    while True:
        for msg in client.receive_messages(messages_per_page=4, visibility_timeout=30):
            try:
                user_fn(func.QueueMessage(id=msg.id, body=msg.content.encode()))
                client.delete_message(msg)
            except Exception as exc:  # message becomes visible again (retry)
                print(f"[{queue_name}] error: {exc}", flush=True)
        time.sleep(1)


if __name__ == "__main__":
    for name, fn_ in QUEUE_FUNCS:
        threading.Thread(target=poll, args=(name, fn_), daemon=True).start()
    port = int(os.getenv("PORT", "7071"))
    print(f"Local host on http://localhost:{port}  routes={[r[0].pattern for r in HTTP_ROUTES]} "
          f"queues={[q for q, _ in QUEUE_FUNCS]}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
