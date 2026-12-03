# 🏦 Pension Intake AI

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![OpenTofu](https://img.shields.io/badge/OpenTofu-1.13-FFDA18?logo=opentofu&logoColor=black)
![Azure](https://img.shields.io/badge/built%20on-Azure-0078D4?logo=microsoftazure&logoColor=white)
![AWS](https://img.shields.io/badge/built%20on-AWS-FF9900?logo=amazonwebservices&logoColor=white)
![Architecture](https://img.shields.io/badge/architecture-hexagonal-6E40C9)

**Intelligent request intake for pension funds.** Citizens send their requests (retirement, fund withdrawals, transfers…) as documents. Pension Intake AI reads them, classifies and summarizes them with an LLM, screens them for harmful content, makes them searchable by meaning, and hands each one to a human analyst whose decision closes the case and notifies the applicant.

The same solution is built **twice, end to end**: once on **Azure** and once on **AWS**. Each implementation stands on its own, with its own infrastructure as code, deploy guide and teardown. Pick the cloud you want to explore.

## ✨ What it does

- 📄 **Receives** requests and documents through a secured API and keeps a full audit trail.
- 🔍 **Reads** scanned documents with OCR.
- 🛡️ **Screens** the content before and after the LLM, so harmful input never reaches the model.
- 🧠 **Classifies and summarizes** each request against a closed list of request types.
- 🔎 **Indexes** it for semantic search, so analysts find similar cases by meaning.
- 🧑‍💼 **Routes** it to an analyst portal; a human always makes the final decision.
- ✉️ **Closes** the case, notifies the applicant and registers the result in the core system.

## ☁️ Choose your cloud

### <img src="https://img.shields.io/badge/-Azure-0078D4?logo=microsoftazure&logoColor=white" height="22"> Azure implementation

![Azure logical architecture](docs/P1_Arquitectura_Logica_Azure.gif)

**Stack:** API Management · Functions Flex Consumption · Blob Storage · Event Grid + Storage Queues · Cosmos DB serverless · Document Intelligence · Azure OpenAI (`gpt-4.1-mini`, `text-embedding-3-small`) · AI Content Safety · AI Search · Communication Services Email · Static Web Apps + Entra ID

**Status:** ✅ Deployed and validated end to end on a real subscription.

➡️ **[Start with Azure](azure/)** · diagrams: logical [PNG](docs/P1_Arquitectura_Logica_Azure.png) · [drawio](docs/P1_Arquitectura_Logica_Azure.drawio), physical [PNG](docs/P1_Arquitectura_Fisica_Azure.png) · [drawio](docs/P1_Arquitectura_Fisica_Azure.drawio)

<details>
<summary>🗺️ Azure physical architecture (network, subscriptions, private endpoints)</summary>

![Azure physical architecture](docs/P1_Arquitectura_Fisica_Azure.gif)

</details>

### <img src="https://img.shields.io/badge/-AWS-FF9900?logo=amazonwebservices&logoColor=white" height="22"> AWS implementation

![AWS logical architecture](docs/P1_Arquitectura_Logica_AWS.gif)

**Stack:** API Gateway HTTP API + Cognito · Lambda (arm64) · S3 · EventBridge + SQS · SNS · DynamoDB · Textract · Bedrock (Claude Haiku, Titan Embeddings v2) · Bedrock Guardrails · S3 Vectors · SES

**Status:** ✅ Runs end to end on local emulators · ☁️ cloud deploy next.

➡️ **[Start with AWS](aws/)** · diagrams: logical [PNG](docs/P1_Arquitectura_Logica_AWS.png) · [drawio](docs/P1_Arquitectura_Logica_AWS.drawio), physical [PNG](docs/P1_Arquitectura_Fisica_AWS.png) · [drawio](docs/P1_Arquitectura_Fisica_AWS.drawio)

<details>
<summary>🗺️ AWS physical architecture (network, accounts, VPC endpoints)</summary>

![AWS physical architecture](docs/P1_Arquitectura_Fisica_AWS.gif)

</details>

## 🔄 How a request flows

```mermaid
flowchart LR
    A[📄 Applicant] -->|submit request| G[🚪 API gateway]
    G --> F1[Intake API]
    F1 -->|document| S[(🗄️ Document storage)]
    F1 -->|RECIBIDO| DB[(📇 Case database)]
    S -->|new document event| Q1[[📨 Intake queue]]
    Q1 --> F2[AI processing]
    F2 --> OCR[🔍 OCR]
    OCR --> CS{🛡️ Content<br/>safety}
    CS -->|ok| LLM[🧠 LLM<br/>classify + summarize]
    CS -->|flagged| MAN[Manual review<br/>not indexed]
    LLM --> IDX[(🔎 Semantic index)]
    F2 -->|EN_REVISION| DB
    P[🧑‍💼 Analyst portal] -->|review + decision| G
    G --> F3[Review API]
    F3 -->|APROBADO / RECHAZADO| Q2[[📨 Decisions]]
    Q2 --> F4[Case closing]
    F4 -->|✉️ email| A
    F4 -->|CERRADO| DB
```

Case states: `RECIBIDO → EN_REVISION → APROBADO | RECHAZADO → CERRADO`, with every transition recorded in the case history.

## 🛡️ Responsible AI

- Harmful input **never reaches the LLM**: content safety screens the OCR text first, and the generated summary afterwards.
- Flagged requests go to a human for manual review and are **kept out of embeddings and semantic search**.
- The model answers against a closed contract (fixed list of request types); anything outside it becomes `OTRO`.
- A human analyst always makes the final decision.

## 🧱 How it is built

Both implementations share one **hexagonal** Python core, so the business rules are written once and each cloud only plugs in its adapters:

```
src/tramites/
  domain.py           # use cases, state machine, classification contract
  ports.py            # interfaces: repository, queues, OCR, LLM, safety, index, notifier
  api.py              # HTTP contract
  adapters/
    azure.py | aws.py # the only cloud-specific code
    mock.py, memory.py
src/function_app.py | src/handlers.py   # thin entry points per platform
```

[`scripts/check_parity.sh`](scripts/check_parity.sh) keeps the shared core identical in both folders.

- 🧱 **IaC**: OpenTofu, with state and runs in a self-hosted [Terrakube](https://github.com/mbarretot/architecture-projects/tree/main/platform/terrakube) so every plan and apply can be inspected.
- 🐳 **Local first**: each cloud runs end to end on Floci emulators with AI stand-ins (`AI_MODE=mock`) before any real deploy.
- 🧪 **Tests**: `pytest` for the domain and API contract, an HTTP end-to-end script and demo data.
- 💸 **Cost first**: serverless pay-per-use SKUs, a monthly budget alert and a documented teardown.
- 🔐 **No secrets in git**: credentials live in the cloud (Managed Identity, Key Vault, IAM) or in Terrakube sensitive variables.

## 🚀 Quick start

```bash
git clone https://github.com/mbarretot/pension-intake-ai.git
cd pension-intake-ai/azure      # or: cd pension-intake-ai/aws
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/python -m pytest
```

Then follow [`azure/README.md`](azure/README.md) or [`aws/README.md`](aws/README.md) for the local run, the cloud deploy and the teardown.

## 📁 Repository layout

```
azure/     Azure implementation: src, infra, portal, scripts, tests
aws/       AWS implementation: same layout
docs/      Architecture diagrams (.gif, .png, .drawio)
scripts/   Shared-core parity check
```

Part of [architecture-projects](https://github.com/mbarretot/architecture-projects), a portfolio of reference architectures built on Azure and AWS.
