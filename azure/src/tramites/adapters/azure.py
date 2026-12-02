"""Azure adapters. Every client supports two auth modes:

* key / connection string (local emulator), or
* Managed Identity via DefaultAzureCredential (cloud, no secrets in code).
"""

from __future__ import annotations

import base64
import json
import os
from functools import lru_cache
from typing import Any

from ..domain import Tramite, cosine


@lru_cache(maxsize=1)
def credential():
    from azure.identity import DefaultAzureCredential
    return DefaultAzureCredential()


# ---------- Storage (Blob + Queue) ----------

def _storage_conn() -> str | None:
    return os.getenv("TRAMITES_STORAGE")


class BlobDocs:
    def __init__(self, container: str):
        from azure.storage.blob import BlobServiceClient
        conn = _storage_conn()
        svc = (BlobServiceClient.from_connection_string(conn) if conn
               else BlobServiceClient(os.environ["TRAMITES_STORAGE__blobServiceUri"], credential()))
        self.container = svc.get_container_client(container)

    def put(self, key: str, data: bytes, content_type: str) -> None:
        from azure.storage.blob import ContentSettings
        self.container.upload_blob(key, data, overwrite=True,
                                   content_settings=ContentSettings(content_type=content_type))

    def get(self, key: str) -> bytes:
        return self.container.download_blob(key).readall()


class StorageQueue:
    """Plain-text JSON messages (host.json sets messageEncoding = none)."""

    def __init__(self, name: str):
        from azure.storage.queue import QueueClient
        conn = _storage_conn()
        self.client = (QueueClient.from_connection_string(conn, name) if conn
                       else QueueClient(os.environ["TRAMITES_STORAGE__queueServiceUri"], name, credential=credential()))

    def publish(self, message: dict[str, Any]) -> None:
        self.client.send_message(json.dumps(message))


def parse_queue_message(raw: str) -> dict[str, Any]:
    """Accepts our own JSON, base64 JSON, or an Event Grid BlobCreated event."""
    try:
        msg = json.loads(raw)
    except json.JSONDecodeError:
        msg = json.loads(base64.b64decode(raw))
    if isinstance(msg, list):  # Event Grid batches
        msg = msg[0]
    if "subject" in msg and "/blobs/" in msg.get("subject", ""):
        return {"key": msg["subject"].split("/blobs/", 1)[1]}
    return msg


# ---------- Cosmos DB ----------

def _cosmos_container(name: str):
    from azure.cosmos import CosmosClient
    endpoint = os.environ["COSMOS_ENDPOINT"]
    key = os.getenv("COSMOS_KEY")
    client = CosmosClient(endpoint, credential=key or credential())
    return client.get_database_client(os.getenv("COSMOS_DATABASE", "tramites")).get_container_client(name)


class CosmosRepo:
    def __init__(self, container: str = "solicitudes"):
        self.c = _cosmos_container(container)

    def save(self, tramite: Tramite) -> None:
        self.c.upsert_item(tramite.to_dict())

    def get(self, tid: str) -> Tramite | None:
        from azure.cosmos.exceptions import CosmosResourceNotFoundError
        try:
            return Tramite.from_dict(self.c.read_item(tid, partition_key=tid))
        except CosmosResourceNotFoundError:
            return None

    def list_by_estado(self, estado: str) -> list[Tramite]:
        items = self.c.query_items("SELECT * FROM c WHERE c.estado = @e",
                                   parameters=[{"name": "@e", "value": estado}],
                                   enable_cross_partition_query=True)
        return [Tramite.from_dict(i) for i in items]


class CosmosVectorIndex:
    """Low-cost fallback index (brute-force cosine). Used locally, where AI Search is not emulated."""

    def __init__(self, container: str = "indice"):
        self.c = _cosmos_container(container)

    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None:
        self.c.upsert_item({"id": tid, **fields, "vector": vector})

    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]:
        items = self.c.query_items("SELECT c.id, c.tipo, c.resumen, c.vector FROM c",
                                   enable_cross_partition_query=True)
        scored = [{"id": i["id"], "tipo": i.get("tipo"), "resumen": i.get("resumen"),
                   "score": round(cosine(vector, i["vector"]), 4)} for i in items]
        return sorted(scored, key=lambda r: r["score"], reverse=True)[:top]


# ---------- Azure AI services ----------

class DocumentIntelligenceOcr:
    def __init__(self):
        from azure.ai.documentintelligence import DocumentIntelligenceClient
        from azure.core.credentials import AzureKeyCredential
        key = os.getenv("DOCINTEL_KEY")
        self.client = DocumentIntelligenceClient(os.environ["DOCINTEL_ENDPOINT"],
                                                 AzureKeyCredential(key) if key else credential())

    def extract_text(self, data: bytes, content_type: str) -> str:
        if content_type.startswith("text/"):
            return data.decode("utf-8", errors="ignore")
        poller = self.client.begin_analyze_document("prebuilt-read", body=data,
                                                    content_type="application/octet-stream")
        return poller.result().content or ""


_PROMPT = """Eres un asistente de una AFP que clasifica solicitudes de trámite.
Devuelve SOLO un JSON con las claves:
  "tipo": uno de JUBILACION, RETIRO_FONDOS, AFILIACION, TRASPASO, OTRO
  "resumen": máximo 3 oraciones en español
  "entidades": objeto con datos clave (dni, nombre, montos, fechas) si existen
Texto del documento:
"""


class AzureOpenAILlm:
    def __init__(self):
        from openai import AzureOpenAI
        endpoint = os.environ["AOAI_ENDPOINT"]
        key = os.getenv("AOAI_KEY")
        kwargs: dict[str, Any] = {"azure_endpoint": endpoint, "api_version": os.getenv("AOAI_API_VERSION", "2024-10-21")}
        if key:
            kwargs["api_key"] = key
        else:
            from azure.identity import get_bearer_token_provider
            kwargs["azure_ad_token_provider"] = get_bearer_token_provider(
                credential(), "https://cognitiveservices.azure.com/.default")
        self.client = AzureOpenAI(**kwargs)
        self.chat_deployment = os.getenv("AOAI_CHAT_DEPLOYMENT", "gpt-4o-mini")
        self.embed_deployment = os.getenv("AOAI_EMBED_DEPLOYMENT", "text-embedding-3-small")

    def analyze(self, text: str) -> dict[str, Any]:
        resp = self.client.chat.completions.create(
            model=self.chat_deployment, temperature=0, max_tokens=400,
            response_format={"type": "json_object"},
            messages=[{"role": "user", "content": _PROMPT + text[:12000]}])
        return json.loads(resp.choices[0].message.content or "{}")

    def embed(self, text: str) -> list[float]:
        return self.client.embeddings.create(model=self.embed_deployment, input=text[:8000]).data[0].embedding


class ContentSafetyFilter:
    def __init__(self):
        from azure.ai.contentsafety import ContentSafetyClient
        from azure.core.credentials import AzureKeyCredential
        key = os.getenv("CONTENT_SAFETY_KEY")
        self.client = ContentSafetyClient(os.environ["CONTENT_SAFETY_ENDPOINT"],
                                          AzureKeyCredential(key) if key else credential())
        self.threshold = int(os.getenv("CONTENT_SAFETY_THRESHOLD", "4"))

    def is_harmful(self, text: str) -> bool:
        from azure.ai.contentsafety.models import AnalyzeTextOptions
        if not text.strip():
            return False
        result = self.client.analyze_text(AnalyzeTextOptions(text=text[:10000]))
        return any((c.severity or 0) >= self.threshold for c in result.categories_analysis)


class AiSearchIndex:
    _ensured = False

    def __init__(self):
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient
        from azure.search.documents.indexes import SearchIndexClient
        endpoint = os.environ["SEARCH_ENDPOINT"]
        key = os.getenv("SEARCH_KEY")
        cred = AzureKeyCredential(key) if key else credential()
        self.name = os.getenv("SEARCH_INDEX", "idx-tramites")
        self.dims = int(os.getenv("EMBED_DIMS", "1536"))
        self.admin = SearchIndexClient(endpoint, cred)
        self.client = SearchClient(endpoint, self.name, cred)

    def _ensure(self) -> None:
        if AiSearchIndex._ensured:
            return
        from azure.search.documents.indexes.models import (
            HnswAlgorithmConfiguration, SearchableField, SearchField, SearchFieldDataType,
            SearchIndex, SimpleField, VectorSearch, VectorSearchProfile)
        index = SearchIndex(name=self.name, fields=[
            SimpleField(name="id", type=SearchFieldDataType.String, key=True),
            SimpleField(name="tipo", type=SearchFieldDataType.String, filterable=True),
            SearchableField(name="resumen", analyzer_name="es.microsoft"),
            SearchableField(name="solicitante"),
            SearchableField(name="texto", analyzer_name="es.microsoft"),
            SearchField(name="vector", type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                        searchable=True, vector_search_dimensions=self.dims,
                        vector_search_profile_name="hnsw"),
        ], vector_search=VectorSearch(
            algorithms=[HnswAlgorithmConfiguration(name="hnsw-algo")],
            profiles=[VectorSearchProfile(name="hnsw", algorithm_configuration_name="hnsw-algo")]))
        self.admin.create_or_update_index(index)
        AiSearchIndex._ensured = True

    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None:
        self._ensure()
        self.client.merge_or_upload_documents([{"id": tid, **fields, "vector": vector}])

    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]:
        from azure.search.documents.models import VectorizedQuery
        self._ensure()
        results = self.client.search(search_text=query, top=top, select=["id", "tipo", "resumen"],
                                     vector_queries=[VectorizedQuery(vector=vector, k_nearest_neighbors=top,
                                                                     fields="vector")])
        return [{"id": r["id"], "tipo": r["tipo"], "resumen": r["resumen"],
                 "score": round(r["@search.score"], 4)} for r in results]


class AcsEmailNotifier:
    def __init__(self):
        from azure.communication.email import EmailClient
        self.client = EmailClient.from_connection_string(os.environ["ACS_CONNECTION_STRING"])
        self.sender = os.environ["ACS_SENDER"]

    def notify(self, to: str, subject: str, body: str) -> None:
        self.client.begin_send({
            "senderAddress": self.sender,
            "recipients": {"to": [{"address": to}]},
            "content": {"subject": subject, "plainText": body},
        }).result()
