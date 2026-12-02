"""Composition root: builds the service from environment variables.

AI_MODE        mock | azure      (mock = local, no AI cost)
INDEX_BACKEND  cosmos | aisearch
NOTIFIER       log | acs
PUBLISH_INGESTA true when there is no Event Grid (local emulator)
CORE_URL       optional HTTP endpoint for the core system
"""

from __future__ import annotations

import os
from functools import lru_cache

from .adapters import azure as az
from .adapters import mock
from .domain import Deps, TramitesService


def _flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).lower() in {"1", "true", "yes"}


@lru_cache(maxsize=1)
def service() -> TramitesService:
    ai_azure = os.getenv("AI_MODE", "mock") == "azure"
    deps = Deps(
        repo=az.CosmosRepo(),
        docs=az.BlobDocs(os.getenv("DOCS_CONTAINER", "documentos")),
        ingesta=az.StorageQueue("ingesta") if _flag("PUBLISH_INGESTA") else None,
        decisiones=az.StorageQueue("decisiones"),
        ocr=az.DocumentIntelligenceOcr() if ai_azure else mock.MockOcr(),
        llm=az.AzureOpenAILlm() if ai_azure else mock.MockLlm(),
        safety=az.ContentSafetyFilter() if ai_azure else mock.MockSafety(),
        index=az.AiSearchIndex() if os.getenv("INDEX_BACKEND", "cosmos") == "aisearch" else az.CosmosVectorIndex(),
        notifier=az.AcsEmailNotifier() if os.getenv("NOTIFIER", "log") == "acs" else mock.LogNotifier(),
        core=mock.HttpCore(os.environ["CORE_URL"]) if os.getenv("CORE_URL") else mock.LogCore(),
    )
    return TramitesService(deps)
