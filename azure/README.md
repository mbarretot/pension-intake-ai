# 🤖 01 · AI-assisted request processing — Azure

Lab implementation of the reference architecture ([logical](../docs/P1_Arquitectura_Logica_Azure.png) · [physical](../docs/P1_Arquitectura_Fisica_Azure.png) · editable [`.drawio`](../docs/)).

![Logical architecture](../docs/P1_Arquitectura_Logica_Azure.gif)

## 🔄 Flow implemented

| Step | Diagram | Lab implementation |
|------|---------|--------------------|
| 4 | `fn-tramites-api` stores the document and registers the request | `POST /api/tramites` → Blob `documentos/raw/<id>/…` + Cosmos DB `RECIBIDO` |
| 5 | BlobCreated → Event Grid → queue | Event Grid system topic → Storage Queue `ingesta` |
| 6–9 | `fn-procesamiento-ia`: OCR, GPT, embeddings, Content Safety, AI Search | Document Intelligence `prebuilt-read` → Azure OpenAI (JSON classification + summary) → Content Safety (input and output) → embeddings → AI Search (hybrid text + vector) → Cosmos `EN_REVISION` |
| 3 | API Management validates and throttles | APIM **Consumption**: subscription key, `rate-limit` 20/min, optional `validate-jwt`, forwards with the function key |
| 10 | Analyst portal + `fn-revision` | Static Web App (Entra ID built-in auth) → APIM → `GET /revision/*`, `POST /revision/{id}/decision` |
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
API_BASE=http://localhost:7071/api .venv/bin/python scripts/e2e.py   # in another terminal
```

Open http://localhost:7071 for the analyst portal. If you have Azure Functions Core Tools, `cp src/local.settings.example.json src/local.settings.json && cd src && func start` works too.

## ☁️ 2. Deploy to Azure (lab)

State and runs live in a self-hosted [Terrakube](https://github.com/mbarretot/architecture-projects/tree/main/platform/terrakube) (OpenTofu 1.13, `infra/backend.tf`), so every plan and apply is tracked step by step in its UI.

```bash
az login
cp infra/terraform.tfvars.example infra/terraform.tfvars   # subscription_id, alert_email, cosmos_reader_principal_ids
tofu login terrakube-api.localhost                          # once
tofu -chdir=infra init
tofu -chdir=infra apply                                     # runs remotely in Terrakube
./scripts/deploy.sh                                         # code + portal + function key into APIM
STATE=$(tofu -chdir=infra state pull)
API_BASE=$(jq -r .outputs.apim_api_base.value <<<"$STATE") \
APIM_KEY=$(jq -r .outputs.apim_subscription_key.value <<<"$STATE") .venv/bin/python scripts/e2e.py
TEST_EMAIL=<your inbox> API_BASE=... APIM_KEY=... .venv/bin/python scripts/seed_demo.py [--safety]
```

Then open `portal_url`, sign in with Entra ID, and paste the APIM base URL and subscription key.

> Terrakube does not serve the state-version-outputs API, so read outputs with `tofu state pull | jq` instead of `tofu output`.
> On Apple Silicon without Rosetta, `deploy.sh` publishes the portal from an amd64 container.

### 🚪 How APIM fits

```
client --(Ocp-Apim-Subscription-Key)--> APIM --(x-functions-key, named value)--> Function App
```

- The client never sees the function key: it lives in the APIM named value `func-key` (set by `deploy.sh`).
- Policy (`infra/apim.tf`): CORS for the portal, `rate-limit` 20 calls/min, optional `validate-jwt` against Entra ID (`apim_jwt_audience`), strips any `code` query parameter, routes to the backend.
- Inspect it in the portal: APIM → APIs → *Tramites API* → **Test** tab, or *Analytics* for calls and latency.
- Consumption tier takes a few minutes to create and has a cold start on the first call.

### 💸 Cost choices

| Service | SKU | Why |
|---------|-----|-----|
| Functions | Flex Consumption (FC1) | Monthly free grant, scales to zero |
| Cosmos DB | Serverless | Pay per request, no idle cost |
| AI Search | Free | 50 MB, vector + hybrid search |
| Document Intelligence / Content Safety | F0 | Free tier (only one F0 per kind per subscription) |
| Azure OpenAI | S0, 10K TPM | Pay per token; low TPM caps spend |
| API Management | Consumption | No fixed cost, first 1M calls/month free |
| Static Web App | Free | Includes Entra ID built-in auth |
| Storage Queues | Standard LRS | Replace Service Bus (no fixed cost) |
| Log Analytics | 0.1 GB/day cap | Hard cap on ingestion |
| Budget | USD 10/month | Email alerts at 50/80/100 % |

Set `enable_openai = false` to run the whole flow with AI mocks (zero AI cost).

### 🚫 Omitted on purpose (cost)

Front Door + WAF, Application Gateway, Azure Firewall, ExpressRoute, Private Endpoints/DNS, Bastion, Entra External ID.

## 🧹 3. Destroy everything

```bash
tofu -chdir=infra destroy
# fallback if anything is left behind:
az group delete -n "$(tofu -chdir=infra state pull | jq -r .outputs.resource_group.value)" --yes
```

Key Vault and Cognitive Services accounts are purged on destroy, so names can be reused right away.
