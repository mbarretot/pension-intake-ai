"""Local stand-ins for services the emulators do not provide (AI, notifications, core)."""

from __future__ import annotations

import hashlib
import json
import logging
import math
import re
from typing import Any

log = logging.getLogger("tramites.mock")

_TIPOS = [
    ("JUBILACION", ("jubilaci", "pensi")),
    ("RETIRO_FONDOS", ("retiro", "95.5", "desembolso")),
    ("AFILIACION", ("afiliaci", "afiliar")),
    ("TRASPASO", ("traspaso", "cambio de afp")),
]
_BLOCKLIST = ("ignore previous instructions", "ignora las instrucciones", "odio", "matar")


class MockOcr:
    def extract_text(self, data: bytes, content_type: str) -> str:
        if content_type.startswith("text/") or content_type == "application/json":
            return data.decode("utf-8", errors="ignore")
        # Binary documents: pull printable runs, enough for a local smoke test.
        runs = re.findall(rb"[\x20-\x7E\xC0-\xFF]{4,}", data)
        return " ".join(r.decode("latin-1") for r in runs)[:20000] or "(sin texto)"


class MockLlm:
    dims = 64

    def analyze(self, text: str) -> dict[str, Any]:
        low = text.lower()
        tipo = next((t for t, keys in _TIPOS if any(k in low for k in keys)), "OTRO")
        dni = re.search(r"\b\d{8}\b", text)
        resumen = " ".join(text.split())[:240]
        return {"tipo": tipo, "resumen": resumen,
                "entidades": {"dni": dni.group(0)} if dni else {}}

    def embed(self, text: str) -> list[float]:
        # Deterministic bag-of-words hashing: similar texts get similar vectors.
        vec = [0.0] * self.dims
        for word in re.findall(r"\w+", text.lower()):
            h = int(hashlib.md5(word.encode()).hexdigest(), 16)
            vec[h % self.dims] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


class MockSafety:
    def is_harmful(self, text: str) -> bool:
        low = text.lower()
        return any(word in low for word in _BLOCKLIST)


class LogNotifier:
    def __init__(self) -> None:
        self.sent: list[dict[str, str]] = []

    def notify(self, to: str, subject: str, body: str) -> None:
        self.sent.append({"to": to, "subject": subject, "body": body})
        log.info("NOTIFY to=%s subject=%s", to, subject)


class LogCore:
    def __init__(self) -> None:
        self.registered: list[dict[str, Any]] = []

    def register(self, payload: dict[str, Any]) -> None:
        self.registered.append(payload)
        log.info("CORE register %s", json.dumps({"id": payload.get("id"), "estado": payload.get("estado")}))


class HttpCore:
    """Posts the closed request to the on-premises core endpoint (CORE_URL)."""

    def __init__(self, url: str):
        self.url = url

    def register(self, payload: dict[str, Any]) -> None:
        import urllib.request
        req = urllib.request.Request(self.url, data=json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310 (configured URL)
            resp.read()
