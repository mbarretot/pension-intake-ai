# 🤖 01 · AI-assisted request processing — Azure

Lab implementation of the logical architecture in [`docs/proyecto1/P1_Arquitectura_Logica_Azure.drawio`](../docs/proyecto1/P1_Arquitectura_Logica_Azure.drawio).

![Logical architecture](../docs/proyecto1/P1_Arquitectura_Logica_Azure.png)

## 🔄 Flow implemented

| Step | Diagram | Lab implementation |
|------|---------|--------------------|
| 4 | `fn-tramites-api` stores the document and registers the request | `POST /api/tramites` → Blob `documentos/raw/<id>/…` + Cosmos DB `RECIBIDO` |
| 5 | BlobCreated → Event Grid → queue | Event Grid system topic → Storage Queue `ingesta` |
| 6–9 | `fn-procesamiento-ia`: OCR, GPT, embeddings, Content Safety, AI Search | Document Intelligence `prebuilt-read` → Azure OpenAI (JSON classification + summary) → Content Safety (input and output) → embeddings → AI Search (hybrid text + vector) → Cosmos `EN_REVISION` |
| 10 | Analyst portal + `fn-revision` | Static Web App (Entra ID built-in auth) → `GET /api/revision/*`, `POST /api/revision/{id}/decision` |
| 11 | Decision → `fn-cierre-tramite` → Communication Services | Storage Queue `decisiones` → ACS Email → Cosmos `CERRADO` |
| 12 | Register in core (on-prem) | `CORE_URL` HTTP call (logged when unset) |

## 📁 Layout

```
src/
  function_app.py          # 4 logical functions in one Function App (Python v2 model)
  tramites/domain.py       # use cases + state machine (cloud-agnostic)
  tramites/ports.py        # interfaces
  tramites/adapters/       # azure.py (real), mock.py (local AI stand-ins), memory.py (tests)
portal/                    # analyst portal (static HTML)
infra/                     # Terraform
scripts/                   # setup_local, local_host, e2e, deploy
tests/                     # pytest
```

## 🧪 1. Run locally on Floci

The emulator provides Blob, Queue and Cosmos DB. AI services, Event Grid delivery and email are replaced by local stand-ins (`AI_MODE=mock`, `PUBLISH_INGESTA=true`, `NOTIFIER=log`).

```bash
python3 -m venv .venv && .venv/bin/pip install -r src/requirements.txt pytest
.venv/bin/python -m pytest                    # unit tests
.venv/bin/python scripts/setup_local.py       # containers, queues, Cosmos DB
.venv/bin/python scripts/local_host.py        # local Functions host + portal on :7071
.venv/bin/python scripts/e2e.py               # in another terminal
```

Open http://localhost:7071 for the analyst portal. If you have Azure Functions Core Tools, `cp src/local.settings.example.json src/local.settings.json && cd src && func start` works too.

## ☁️ 2. Deploy to Azure (lab)

```bash
az login
cp infra/terraform.tfvars.example infra/terraform.tfvars   # subscription_id, alert_email
terraform -chdir=infra init
terraform -chdir=infra apply
./scripts/deploy.sh                                       # code + portal, prints the function key
API_BASE=$(terraform -chdir=infra output -raw api_base) API_KEY=<key> .venv/bin/python scripts/e2e.py
```

Then open `portal_url`, sign in with Entra ID, and paste the API base and the function key.

### 💸 Cost choices

| Service | SKU | Why |
|---------|-----|-----|
| Functions | Flex Consumption (FC1) | Monthly free grant, scales to zero |
| Cosmos DB | Serverless | Pay per request, no idle cost |
| AI Search | Free | 50 MB, vector + hybrid search |
| Document Intelligence / Content Safety | F0 | Free tier (only one F0 per kind per subscription) |
| Azure OpenAI | S0, 10K TPM | Pay per token; low TPM caps spend |
| Static Web App | Free | Includes Entra ID built-in auth |
| Storage Queues | Standard LRS | Replace Service Bus (no fixed cost) |
| Log Analytics | 0.1 GB/day cap | Hard cap on ingestion |
| Budget | USD 10/month | Email alerts at 50/80/100 % |

Set `enable_openai = false` to run the whole flow with AI mocks (zero AI cost).

### 🚫 Omitted on purpose (cost)

Front Door + WAF, Application Gateway, API Management, Azure Firewall, ExpressRoute, Private Endpoints/DNS, Bastion, Entra External ID. The function key stands in for APIM/JWT validation on the applicant API.

## 🧹 3. Destroy everything

```bash
terraform -chdir=infra destroy
# fallback if anything is left behind:
az group delete -n "$(terraform -chdir=infra output -raw resource_group)" --yes
```

Key Vault and Cognitive Services accounts are purged on destroy, so names can be reused right away.
