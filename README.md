# 🤖 Trámites IA · AI-assisted request processing on Azure and AWS

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![OpenTofu](https://img.shields.io/badge/OpenTofu-1.13-FFDA18?logo=opentofu&logoColor=black)
![Azure](https://img.shields.io/badge/Azure-Functions%20·%20OpenAI%20·%20AI%20Search-0078D4?logo=microsoftazure&logoColor=white)
![AWS](https://img.shields.io/badge/AWS-Lambda%20·%20Bedrock%20·%20Textract-FF9900?logo=amazonwebservices&logoColor=white)
![Architecture](https://img.shields.io/badge/architecture-hexagonal-6E40C9)

A pension fund receives citizen requests (retirement, fund withdrawals, transfers…) as documents. The system extracts the text, classifies and summarizes it with an LLM, screens it for harmful content, makes it searchable by meaning, and routes it to a human analyst whose decision closes the request and notifies the applicant.

One domain, **two clouds**: the same Python core runs on Azure and AWS, tested locally against cloud emulators and deployed with free or pay-per-use SKUs and a documented teardown.

| Azure | AWS |
|-------|-----|
| ![Azure logical architecture](docs/P1_Arquitectura_Logica_Azure.gif) | ![AWS logical architecture](docs/P1_Arquitectura_Logica_AWS.gif) |

## 📊 Azure vs AWS at a glance

| | Azure | AWS |
|---|---|---|
| Implementation | [`azure/`](azure/) | [`aws/`](aws/) |
| Status | ✅ Deployed and validated end to end on a real subscription (via APIM) | ✅ End to end on Floci · ☁️ cloud deploy next |
| Region | East US 2 | us-east-1 |
| Entry point | API Management → Functions Flex Consumption | API Gateway HTTP API → Lambda (arm64) |
| AI | Document Intelligence · Azure OpenAI · Content Safety · AI Search | Textract · Bedrock (Claude, Titan) · Guardrails · S3 Vectors |
| IaC | OpenTofu + Terrakube (`tramites-ia-azure`) | OpenTofu + Terrakube (`tramites-ia-aws`) |
| Teardown | [`azure/README.md`](azure/README.md) | [`aws/README.md`](aws/README.md) |

## ☁️ Service mapping

| Capability | Azure | AWS |
|------------|-------|-----|
| API gateway | API Management (Consumption) | API Gateway HTTP API (+ Cognito JWT) |
| Compute | Functions Flex Consumption | Lambda (arm64) |
| Documents | Blob Storage | S3 |
| Events / queues | Event Grid → Storage Queues | EventBridge → SQS, SNS |
| Database | Cosmos DB serverless | DynamoDB |
| OCR | Document Intelligence | Textract |
| LLM + embeddings | Azure OpenAI (`gpt-4.1-mini`, `text-embedding-3-small`) | Bedrock (Claude Haiku, Titan Embed v2) |
| Content safety | Azure AI Content Safety | Bedrock Guardrails |
| Semantic search | AI Search (hybrid, `es.microsoft` analyzer) | S3 Vectors / DynamoDB |
| Notifications | Communication Services Email | SES |
| Analyst portal | Static Web Apps + Entra ID | Static HTML + Cognito |
| Cost guardrail | Budget (USD 10) | AWS Budgets |

## 🗺️ Architecture diagrams

Animated GIFs for reading the flow, PNGs for print and slides, and editable `.drawio` sources.

### Logical

| Azure | AWS |
|-------|-----|
| [GIF](docs/P1_Arquitectura_Logica_Azure.gif) · [PNG](docs/P1_Arquitectura_Logica_Azure.png) · [drawio](docs/P1_Arquitectura_Logica_Azure.drawio) | [GIF](docs/P1_Arquitectura_Logica_AWS.gif) · [PNG](docs/P1_Arquitectura_Logica_AWS.png) · [drawio](docs/P1_Arquitectura_Logica_AWS.drawio) |

### Physical (network, accounts and subscriptions)

| Azure | AWS |
|-------|-----|
| ![Azure physical architecture](docs/P1_Arquitectura_Fisica_Azure.gif) | ![AWS physical architecture](docs/P1_Arquitectura_Fisica_AWS.gif) |
| [GIF](docs/P1_Arquitectura_Fisica_Azure.gif) · [PNG](docs/P1_Arquitectura_Fisica_Azure.png) · [drawio](docs/P1_Arquitectura_Fisica_Azure.drawio) | [GIF](docs/P1_Arquitectura_Fisica_AWS.gif) · [PNG](docs/P1_Arquitectura_Fisica_AWS.png) · [drawio](docs/P1_Arquitectura_Fisica_AWS.drawio) |

## 🔄 Request lifecycle

```mermaid
flowchart LR
    A[📄 Applicant] -->|POST /tramites| G[🚪 API gateway<br/>APIM · HTTP API]
    G --> F1[fn-tramites-api]
    F1 -->|document| S[(🗄️ Blob · S3)]
    F1 -->|RECIBIDO| DB[(📇 Cosmos DB · DynamoDB)]
    S -->|object created| Q1[[📨 ingesta queue]]
    Q1 --> F2[fn-procesamiento-ia]
    F2 --> OCR[🔍 OCR]
    OCR --> CS{🛡️ Content<br/>Safety}
    CS -->|ok| LLM[🧠 LLM<br/>classify + summarize]
    CS -->|flagged| MAN[REVISION_MANUAL<br/>not indexed]
    LLM --> IDX[(🔎 Semantic index)]
    F2 -->|EN_REVISION| DB
    P[🧑‍💼 Analyst portal] -->|GET /revision/* · decision| G
    G --> F3[fn-revision]
    F3 -->|APROBADO / RECHAZADO| Q2[[📨 decisiones queue]]
    Q2 --> F4[fn-cierre-tramite]
    F4 -->|✉️ email| A
    F4 -->|CERRADO| DB
```

States: `RECIBIDO → EN_REVISION → APROBADO | RECHAZADO → CERRADO`, with every transition recorded in the request's `historial`.

## 🧱 One domain, two clouds

The code follows a **hexagonal architecture**. Business rules never import a cloud SDK:

```
src/tramites/
  domain.py      # use cases, state machine, classification contract (shared)
  ports.py       # interfaces: repository, queues, OCR, LLM, safety, index, notifier (shared)
  api.py         # HTTP contract used by both entry points (shared)
  adapters/
    azure.py | aws.py   # the only cloud-specific code
    mock.py, memory.py  # local stand-ins and test doubles (shared)
src/function_app.py | src/handlers.py   # thin entry points per platform
```

[`scripts/check_parity.sh`](scripts/check_parity.sh) fails if any shared file drifts between the Azure and AWS versions.

## 🛡️ Responsible AI choices

- Harmful input **never reaches the LLM**: Content Safety screens the OCR text first, and the generated summary afterwards.
- Flagged requests go to a human as `REVISION_MANUAL` and are **kept out of embeddings and semantic search**.
- The model answers against a closed contract (fixed list of types). The domain normalizes anything outside it to `OTRO`.
- A human analyst always makes the final decision.

---

## 🧭 Conventions

- 🐍 **Code**: Python 3.12, hexagonal architecture. Only adapters, entry points, bootstrap and infra differ per cloud.
- 🧱 **IaC**: OpenTofu (Terraform compatible) under `azure/infra/` and `aws/infra/`.
- 🛰️ **Tracked runs**: State and runs for both clouds live in a self-hosted [Terrakube](https://github.com/mbarretot/architecture-projects/tree/main/platform/terrakube), so every plan and apply can be inspected step by step.
- 🧪 **Tests**: `pytest` for the domain and API contract, an HTTP end-to-end script (`scripts/e2e.py`) and demo data (`scripts/seed_demo.py`), identical in both clouds.
- 💸 **Cost first**: free tiers or serverless pay-per-use, a monthly budget alert, and a documented teardown.
- 🔐 **No secrets in git**: credentials live in the cloud (Managed Identity, Key Vault) or in Terrakube sensitive variables.

## 🐳 Local development

The project runs first against Floci cloud emulators on OrbStack:

| Container | Port | Use |
|-----------|------|-----|
| `floci-aws` | 4566 | AWS APIs (S3, SQS, SNS, DynamoDB, Lambda, API Gateway…) |
| `floci-azure` | 4577 | Azure APIs (Blob, Queue, Cosmos DB, Key Vault…) |
| `floci-ui` | 4500 | Web console for both |

AI services, Event Grid delivery and email are replaced by local stand-ins (`AI_MODE=mock`), so the full flow runs offline at zero cost.

## 🚀 Quick start

```bash
git clone https://github.com/mbarretot/tramites-ia.git
cd tramites-ia
./scripts/check_parity.sh
cd azure      # or aws
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest
```

Then follow [`azure/README.md`](azure/README.md) or [`aws/README.md`](aws/README.md) for the local run, the cloud deploy and the teardown.

## 📁 Repository layout

```
azure/     Azure implementation (src, infra, portal, scripts, tests)
aws/       AWS implementation (same layout)
docs/      Architecture diagrams (.gif, .png, .drawio)
scripts/   Cross-cloud checks
```

Part of [architecture-projects](https://github.com/mbarretot/architecture-projects), a portfolio of reference architectures built on Azure and AWS.
