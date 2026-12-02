"""In-memory adapters for unit tests."""

from __future__ import annotations

import copy
from typing import Any

from ..domain import Tramite, cosine


class MemoryRepo:
    def __init__(self) -> None:
        self.items: dict[str, dict[str, Any]] = {}

    def save(self, tramite: Tramite) -> None:
        self.items[tramite.id] = copy.deepcopy(tramite.to_dict())

    def get(self, tid: str) -> Tramite | None:
        data = self.items.get(tid)
        return Tramite.from_dict(copy.deepcopy(data)) if data else None

    def list_by_estado(self, estado: str) -> list[Tramite]:
        return [Tramite.from_dict(copy.deepcopy(d)) for d in self.items.values() if d["estado"] == estado]


class MemoryDocs:
    def __init__(self) -> None:
        self.blobs: dict[str, bytes] = {}

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.blobs[key] = data

    def get(self, key: str) -> bytes:
        return self.blobs[key]


class MemoryQueue:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    def publish(self, message: dict[str, Any]) -> None:
        self.messages.append(message)


class MemoryIndex:
    def __init__(self) -> None:
        self.docs: dict[str, tuple[dict[str, Any], list[float]]] = {}

    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None:
        self.docs[tid] = (fields, vector)

    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]:
        scored = [{"id": tid, "score": round(cosine(vector, v), 4), **{k: f[k] for k in ("tipo", "resumen")}}
                  for tid, (f, v) in self.docs.items()]
        return sorted(scored, key=lambda r: r["score"], reverse=True)[:top]
