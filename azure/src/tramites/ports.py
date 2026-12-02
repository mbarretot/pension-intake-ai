"""Ports (hexagonal architecture). Adapters implement these per cloud."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .domain import Tramite


class TramiteRepository(Protocol):
    def save(self, tramite: "Tramite") -> None: ...
    def get(self, tid: str) -> "Tramite | None": ...
    def list_by_estado(self, estado: str) -> list["Tramite"]: ...


class DocumentStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...


class MessagePublisher(Protocol):
    def publish(self, message: dict[str, Any]) -> None: ...


class OcrEngine(Protocol):
    def extract_text(self, data: bytes, content_type: str) -> str: ...


class LanguageModel(Protocol):
    def analyze(self, text: str) -> dict[str, Any]:
        """Return {"tipo": str, "resumen": str, "entidades": dict}."""
    def embed(self, text: str) -> list[float]: ...


class SafetyFilter(Protocol):
    def is_harmful(self, text: str) -> bool: ...


class SearchIndex(Protocol):
    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None: ...
    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]: ...


class Notifier(Protocol):
    def notify(self, to: str, subject: str, body: str) -> None: ...


class CoreSystem(Protocol):
    def register(self, payload: dict[str, Any]) -> None: ...
