"""Domain model and use cases for AI-assisted request ("tramite") processing.

Cloud-agnostic: it only depends on the ports defined in ``ports.py``.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Callable

from .ports import (
    CoreSystem,
    DocumentStore,
    LanguageModel,
    MessagePublisher,
    Notifier,
    OcrEngine,
    SafetyFilter,
    SearchIndex,
    TramiteRepository,
)


class Estado(StrEnum):
    RECIBIDO = "RECIBIDO"
    EN_REVISION = "EN_REVISION"
    APROBADO = "APROBADO"
    RECHAZADO = "RECHAZADO"
    CERRADO = "CERRADO"


DECISIONES = {Estado.APROBADO, Estado.RECHAZADO}

# Classification contract shared by every LLM adapter (Azure OpenAI, Bedrock, mock).
TIPOS = ("JUBILACION", "RETIRO_FONDOS", "AFILIACION", "TRASPASO", "OTRO")
TIPO_REVISION_MANUAL = "REVISION_MANUAL"  # set by the domain, never by the model
PROMPT_CLASIFICACION = f"""Eres un asistente de una AFP que clasifica solicitudes de trámite.
Devuelve SOLO un JSON con las claves:
  "tipo": uno de {", ".join(TIPOS)}
  "resumen": máximo 3 oraciones en español
  "entidades": objeto con datos clave (dni, nombre, montos, fechas) si existen
Texto del documento:
"""


def normalizar_analisis(raw: Any) -> dict[str, Any]:
    """Coerces any model answer into the contract: known tipo, string resumen, dict entidades."""
    raw = raw if isinstance(raw, dict) else {}
    tipo = str(raw.get("tipo") or "").upper()
    resumen = raw.get("resumen")
    entidades = raw.get("entidades")
    return {"tipo": tipo if tipo in TIPOS else "OTRO",
            "resumen": resumen if isinstance(resumen, str) else "",
            "entidades": entidades if isinstance(entidades, dict) else {}}


class TramiteError(Exception):
    """Business rule violation (maps to HTTP 4xx)."""


class TramiteNoEncontrado(TramiteError):
    pass


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Tramite:
    id: str
    solicitante: str
    email: str
    documento_key: str
    content_type: str
    estado: str = Estado.RECIBIDO
    creado_en: str = field(default_factory=utcnow)
    actualizado_en: str = field(default_factory=utcnow)
    tipo: str | None = None
    resumen: str | None = None
    entidades: dict[str, Any] = field(default_factory=dict)
    alerta_contenido: bool = False
    texto_extraido: str | None = None
    decision: str | None = None
    comentario: str | None = None
    analista: str | None = None
    historial: list[dict[str, str]] = field(default_factory=list)

    def transicionar(self, nuevo: Estado, nota: str = "") -> None:
        self.estado = nuevo
        self.actualizado_en = utcnow()
        self.historial.append({"estado": nuevo, "en": self.actualizado_en, "nota": nota})

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Tramite":
        known = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in data.items() if k in known})

    def vista_resumida(self) -> dict[str, Any]:
        d = self.to_dict()
        d.pop("texto_extraido", None)
        return d


def tramite_id_desde_key(key: str) -> str:
    """Document keys follow ``raw/<tramite_id>/<file name>``."""
    parts = key.strip("/").split("/")
    if len(parts) < 3 or parts[0] != "raw":
        raise TramiteError(f"Unexpected document key: {key}")
    return parts[1]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


@dataclass
class Deps:
    repo: TramiteRepository
    docs: DocumentStore
    ingesta: MessagePublisher | None
    decisiones: MessagePublisher
    ocr: OcrEngine
    llm: LanguageModel
    safety: SafetyFilter
    index: SearchIndex
    notifier: Notifier
    core: CoreSystem
    new_id: Callable[[], str] = lambda: uuid.uuid4().hex[:12]


class TramitesService:
    def __init__(self, deps: Deps):
        self.d = deps

    # Step 4: receive the request, store raw document, register as RECIBIDO.
    def registrar(self, solicitante: str, email: str, nombre_archivo: str,
                  contenido: bytes, content_type: str) -> Tramite:
        if not solicitante or not email or "@" not in email:
            raise TramiteError("solicitante and a valid email are required")
        if not contenido:
            raise TramiteError("documento is empty")
        tid = self.d.new_id()
        safe_name = nombre_archivo.replace("/", "_") or "documento"
        key = f"raw/{tid}/{safe_name}"
        tramite = Tramite(id=tid, solicitante=solicitante, email=email,
                          documento_key=key, content_type=content_type)
        tramite.historial.append({"estado": Estado.RECIBIDO, "en": tramite.creado_en, "nota": "recibido"})
        # Register first so the async processor always finds the record.
        self.d.repo.save(tramite)
        self.d.docs.put(key, contenido, content_type)
        # In the cloud the BlobCreated/ObjectCreated event feeds the queue (step 5).
        # Locally there is no event bus, so we publish directly.
        if self.d.ingesta is not None:
            self.d.ingesta.publish({"key": key})
        return tramite

    # Steps 6-9: OCR, LLM classification/summary, safety, embeddings, indexing.
    def procesar(self, key: str) -> Tramite:
        tid = tramite_id_desde_key(key)
        tramite = self._get(tid)
        if tramite.estado != Estado.RECIBIDO:
            return tramite  # idempotent: duplicate event
        contenido = self.d.docs.get(key)
        texto = self.d.ocr.extract_text(contenido, tramite.content_type)

        alerta = self.d.safety.is_harmful(texto)
        if alerta:  # harmful input never reaches the model
            analisis = {"tipo": TIPO_REVISION_MANUAL, "entidades": {},
                        "resumen": "Contenido bloqueado por el filtro de seguridad."}
        else:
            analisis = normalizar_analisis(self.d.llm.analyze(texto))
            if self.d.safety.is_harmful(analisis["resumen"]):
                alerta = True
                analisis["resumen"] = "Resumen bloqueado por el filtro de seguridad."

        tramite.texto_extraido = texto[:20000]
        tramite.tipo = analisis["tipo"]
        tramite.resumen = analisis["resumen"]
        tramite.entidades = analisis["entidades"]
        tramite.alerta_contenido = alerta

        # Flagged content is handled internally only: no embedding call, no semantic-search entry.
        if not alerta:
            vector = self.d.llm.embed(f"{tramite.tipo}\n{tramite.resumen}\n{texto[:6000]}")
            self.d.index.upsert(tramite.id, {
                "tipo": tramite.tipo, "resumen": tramite.resumen,
                "solicitante": tramite.solicitante, "texto": texto[:6000],
            }, vector)
        self.d.docs.put(f"procesado/{tid}/resultado.json",
                        _json_bytes(tramite.vista_resumida()), "application/json")
        tramite.transicionar(Estado.EN_REVISION, "procesado por IA")
        self.d.repo.save(tramite)
        return tramite

    # Step 10: analyst portal.
    def pendientes(self) -> list[Tramite]:
        return self.d.repo.list_by_estado(Estado.EN_REVISION)

    def obtener(self, tid: str) -> Tramite:
        return self._get(tid)

    def buscar(self, consulta: str, top: int = 5) -> list[dict[str, Any]]:
        if not consulta.strip():
            return []
        return self.d.index.search(consulta, self.d.llm.embed(consulta), top)

    # Step 10-11: analyst decision is published to the decision channel.
    def registrar_decision(self, tid: str, decision: str, comentario: str, analista: str) -> Tramite:
        tramite = self._get(tid)
        if tramite.estado != Estado.EN_REVISION:
            raise TramiteError(f"tramite {tid} is {tramite.estado}, expected EN_REVISION")
        try:
            nuevo = Estado(decision.upper())
        except ValueError as exc:
            raise TramiteError("decision must be APROBADO or RECHAZADO") from exc
        if nuevo not in DECISIONES:
            raise TramiteError("decision must be APROBADO or RECHAZADO")
        tramite.decision = nuevo
        tramite.comentario = comentario
        tramite.analista = analista or "analista"
        tramite.transicionar(nuevo, f"decision de {tramite.analista}")
        self.d.repo.save(tramite)
        self.d.decisiones.publish({"id": tid, "decision": nuevo})
        return tramite

    # Steps 11-12: notify applicant and register in the core system.
    def cerrar(self, tid: str) -> Tramite:
        tramite = self._get(tid)
        if tramite.estado == Estado.CERRADO:
            return tramite
        if tramite.estado not in DECISIONES:
            raise TramiteError(f"tramite {tid} has no decision yet")
        asunto = f"Tu trámite {tid} fue {tramite.estado.lower()}"
        cuerpo = (f"Hola {tramite.solicitante},\n\nTu trámite ({tramite.tipo}) fue "
                  f"{tramite.estado.lower()}.\nComentario: {tramite.comentario or '-'}\n")
        self.d.notifier.notify(tramite.email, asunto, cuerpo)
        self.d.core.register(tramite.vista_resumida())
        tramite.transicionar(Estado.CERRADO, "notificado y registrado en core")
        self.d.repo.save(tramite)
        return tramite

    def _get(self, tid: str) -> Tramite:
        tramite = self.d.repo.get(tid)
        if tramite is None:
            raise TramiteNoEncontrado(f"tramite {tid} not found")
        return tramite


def _json_bytes(data: dict[str, Any]) -> bytes:
    import json
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
