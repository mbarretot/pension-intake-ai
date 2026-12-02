"""Composition root (environment driven).

AI_MODE        mock | aws        (mock = local, no AI cost)
INDEX_BACKEND  dynamo | s3vectors
NOTIFIER       log | ses
PUBLISH_INGESTA true when there is no EventBridge rule (local emulator)
"""

from __future__ import annotations

import os
from functools import lru_cache

from .adapters import aws, mock
from .domain import Deps, TramitesService


def _flag(name: str) -> bool:
    return os.getenv(name, "false").lower() in {"1", "true", "yes"}


@lru_cache(maxsize=1)
def service() -> TramitesService:
    ai = os.getenv("AI_MODE", "mock") == "aws"
    index = (aws.S3VectorsIndex(os.environ["VECTOR_BUCKET"], os.getenv("VECTOR_INDEX", "idx-tramites"))
             if os.getenv("INDEX_BACKEND", "dynamo") == "s3vectors"
             else aws.DynamoVectorIndex(os.environ["INDEX_TABLE"]))
    safety = (aws.GuardrailFilter(os.environ["GUARDRAIL_ID"], os.getenv("GUARDRAIL_VERSION", "DRAFT"))
              if ai and os.getenv("GUARDRAIL_ID") else mock.MockSafety())
    deps = Deps(
        repo=aws.DynamoRepo(os.environ["TABLE_NAME"]),
        docs=aws.S3Docs(os.environ["DOCS_BUCKET"]),
        ingesta=aws.SqsPublisher(os.environ["INGESTA_QUEUE_URL"]) if _flag("PUBLISH_INGESTA") else None,
        decisiones=aws.SnsPublisher(os.environ["DECISION_TOPIC_ARN"]),
        ocr=aws.TextractOcr() if ai else mock.MockOcr(),
        llm=aws.BedrockLlm() if ai else mock.MockLlm(),
        safety=safety,
        index=index,
        notifier=aws.SesNotifier(os.environ["SES_SENDER"]) if os.getenv("NOTIFIER", "log") == "ses" else mock.LogNotifier(),
        core=mock.HttpCore(os.environ["CORE_URL"]) if os.getenv("CORE_URL") else mock.LogCore(),
    )
    return TramitesService(deps)
