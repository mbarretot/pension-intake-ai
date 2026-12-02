"""AWS adapters (boto3). Credentials come from the Lambda execution role.

Locally, set AWS_ENDPOINT_URL to the Floci emulator and boto3 routes every call there.
"""

from __future__ import annotations

import json
import os
from decimal import Decimal
from functools import lru_cache
from typing import Any

import boto3

from ..domain import Tramite, cosine


@lru_cache(maxsize=None)
def client(name: str):
    return boto3.client(name)


def _to_dynamo(data: dict[str, Any]) -> dict[str, Any]:
    return json.loads(json.dumps(data), parse_float=Decimal)


def _from_dynamo(item: dict[str, Any]) -> dict[str, Any]:
    def conv(o):
        if isinstance(o, Decimal):
            return int(o) if o == o.to_integral_value() else float(o)
        raise TypeError
    return json.loads(json.dumps(item, default=conv))


# ---------- Persistence ----------

class S3Docs:
    def __init__(self, bucket: str):
        self.bucket = bucket

    def put(self, key: str, data: bytes, content_type: str) -> None:
        client("s3").put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        return client("s3").get_object(Bucket=self.bucket, Key=key)["Body"].read()


class DynamoRepo:
    def __init__(self, table: str):
        self.table = boto3.resource("dynamodb").Table(table)

    def save(self, tramite: Tramite) -> None:
        self.table.put_item(Item=_to_dynamo(tramite.to_dict()))

    def get(self, tid: str) -> Tramite | None:
        item = self.table.get_item(Key={"id": tid}).get("Item")
        return Tramite.from_dict(_from_dynamo(item)) if item else None

    def list_by_estado(self, estado: str) -> list[Tramite]:
        from boto3.dynamodb.conditions import Key
        resp = self.table.query(IndexName="estado-index", KeyConditionExpression=Key("estado").eq(estado))
        return [Tramite.from_dict(_from_dynamo(i)) for i in resp.get("Items", [])]


class DynamoVectorIndex:
    """Low-cost fallback index (brute-force cosine). Used locally / when S3 Vectors is disabled."""

    def __init__(self, table: str):
        self.table = boto3.resource("dynamodb").Table(table)

    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None:
        self.table.put_item(Item={"id": tid, "tipo": fields.get("tipo", ""),
                                  "resumen": fields.get("resumen", ""), "vector": json.dumps(vector)})

    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]:
        items = self.table.scan().get("Items", [])
        scored = [{"id": i["id"], "tipo": i.get("tipo"), "resumen": i.get("resumen"),
                   "score": round(cosine(vector, json.loads(i["vector"])), 4)} for i in items]
        return sorted(scored, key=lambda r: r["score"], reverse=True)[:top]


class S3VectorsIndex:
    def __init__(self, bucket: str, index: str):
        self.bucket, self.index = bucket, index

    def upsert(self, tid: str, fields: dict[str, Any], vector: list[float]) -> None:
        client("s3vectors").put_vectors(vectorBucketName=self.bucket, indexName=self.index, vectors=[{
            "key": tid, "data": {"float32": vector},
            "metadata": {"tipo": fields.get("tipo", ""), "resumen": (fields.get("resumen") or "")[:1000]},
        }])

    def search(self, query: str, vector: list[float], top: int) -> list[dict[str, Any]]:
        resp = client("s3vectors").query_vectors(vectorBucketName=self.bucket, indexName=self.index,
                                                 queryVector={"float32": vector}, topK=top,
                                                 returnMetadata=True, returnDistance=True)
        return [{"id": v["key"], "tipo": v["metadata"].get("tipo"), "resumen": v["metadata"].get("resumen"),
                 "score": round(1 - v.get("distance", 0), 4)} for v in resp["vectors"]]


# ---------- Messaging ----------

class SqsPublisher:
    def __init__(self, queue_url: str):
        self.url = queue_url

    def publish(self, message: dict[str, Any]) -> None:
        client("sqs").send_message(QueueUrl=self.url, MessageBody=json.dumps(message))


class SnsPublisher:
    def __init__(self, topic_arn: str):
        self.arn = topic_arn

    def publish(self, message: dict[str, Any]) -> None:
        client("sns").publish(TopicArn=self.arn, Message=json.dumps(message))


def parse_sqs_body(body: str) -> dict[str, Any]:
    """Accepts our JSON, an SNS envelope or an EventBridge 'Object Created' event."""
    msg = json.loads(body)
    if msg.get("Type") == "Notification" and "Message" in msg:
        msg = json.loads(msg["Message"])
    if msg.get("detail-type") == "Object Created":
        return {"key": msg["detail"]["object"]["key"]}
    return msg


# ---------- AI ----------

class TextractOcr:
    def extract_text(self, data: bytes, content_type: str) -> str:
        if content_type.startswith("text/"):
            return data.decode("utf-8", errors="ignore")
        resp = client("textract").detect_document_text(Document={"Bytes": data})
        return "\n".join(b["Text"] for b in resp["Blocks"] if b["BlockType"] == "LINE")


_PROMPT = """Eres un asistente de una AFP que clasifica solicitudes de trámite.
Devuelve SOLO un JSON con las claves:
  "tipo": uno de JUBILACION, RETIRO_FONDOS, AFILIACION, TRASPASO, OTRO
  "resumen": máximo 3 oraciones en español
  "entidades": objeto con datos clave (dni, nombre, montos, fechas) si existen
Texto del documento:
"""


class BedrockLlm:
    def __init__(self):
        self.model = os.getenv("BEDROCK_CHAT_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
        self.embed_model = os.getenv("BEDROCK_EMBED_MODEL", "amazon.titan-embed-text-v2:0")
        self.dims = int(os.getenv("EMBED_DIMS", "256"))

    def analyze(self, text: str) -> dict[str, Any]:
        resp = client("bedrock-runtime").converse(
            modelId=self.model,
            messages=[{"role": "user", "content": [{"text": _PROMPT + text[:12000]}]}],
            inferenceConfig={"maxTokens": 400, "temperature": 0})
        out = resp["output"]["message"]["content"][0]["text"]
        start, end = out.find("{"), out.rfind("}")
        return json.loads(out[start:end + 1]) if start >= 0 else {"tipo": "OTRO", "resumen": out}

    def embed(self, text: str) -> list[float]:
        body = json.dumps({"inputText": text[:8000], "dimensions": self.dims, "normalize": True})
        resp = client("bedrock-runtime").invoke_model(modelId=self.embed_model, body=body)
        return json.loads(resp["body"].read())["embedding"]


class GuardrailFilter:
    def __init__(self, guardrail_id: str, version: str):
        self.id, self.version = guardrail_id, version

    def is_harmful(self, text: str) -> bool:
        if not text.strip():
            return False
        resp = client("bedrock-runtime").apply_guardrail(
            guardrailIdentifier=self.id, guardrailVersion=self.version, source="INPUT",
            content=[{"text": {"text": text[:10000]}}])
        return resp["action"] == "GUARDRAIL_INTERVENED"


class SesNotifier:
    def __init__(self, sender: str):
        self.sender = sender

    def notify(self, to: str, subject: str, body: str) -> None:
        client("ses").send_email(Source=self.sender, Destination={"ToAddresses": [to]},
                                 Message={"Subject": {"Data": subject}, "Body": {"Text": {"Data": body}}})
