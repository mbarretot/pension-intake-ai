# 🤖 01 · AI-assisted request processing — AWS

Lab implementation of the logical architecture in [`docs/proyecto1/P1_Arquitectura_Logica_AWS.drawio`](../docs/proyecto1/P1_Arquitectura_Logica_AWS.drawio).

![Logical architecture](../docs/proyecto1/P1_Arquitectura_Logica_AWS.png)

## 🔄 Flow implemented

| Step | Diagram | Lab implementation |
|------|---------|--------------------|
| 4 | `fn-tramites-api` stores the document and registers the request | `POST /tramites` (API Gateway HTTP API) → S3 `raw/<id>/…` + DynamoDB `RECIBIDO` |
| 5 | Object Created → EventBridge → SQS | S3 → EventBridge rule → `sqs-ingesta` (+ DLQ) |
| 6–9 | `fn-procesamiento-ia`: Textract, Bedrock, Guardrails, index | Textract `DetectDocumentText` → Bedrock Claude Haiku (JSON classification + summary) → Bedrock Guardrails (input and output) → Titan Embeddings v2 → S3 Vectors → DynamoDB `EN_REVISION` |
| 10 | Analyst portal + `fn-revision` | `portal/index.html` → `GET /revision/*`, `POST /revision/{id}/decision` (Cognito JWT) |
| 11 | `sns-decision` → `fn-cierre-tramite` → SES | SNS → `sqs-cierre` (+ DLQ) → SES email → DynamoDB `CERRADO` |
| 12 | Register in core (on-prem) | `CORE_URL` HTTP call (logged when unset) |

The domain code (`src/tramites/domain.py`) is the same as in the Azure project; only the adapters change.

## 🧪 1. Run locally on Floci (real Terraform + real Lambdas)

Floci runs the Lambdas in containers, so this is a true end-to-end test of the IaC and the code. AI, EventBridge delivery and email use local stand-ins (`enable_ai=false`).

```bash
python3 -m venv .venv && .venv/bin/pip install boto3 pytest
.venv/bin/python -m pytest
terraform -chdir=infra init
terraform -chdir=infra apply -var-file=local.tfvars -state=local.tfstate
ID=$(terraform -chdir=infra output -state=local.tfstate -raw api_id)
API_BASE="http://localhost:4566/restapis/$ID/\$default/_user_request_" .venv/bin/python scripts/e2e.py
```

Clean up with `terraform -chdir=infra destroy -var-file=local.tfvars -state=local.tfstate`.

## ☁️ 2. Deploy to AWS (lab)

Prerequisites: enable model access for Claude Haiku and Titan Embeddings v2 in Bedrock (us-east-1), and verify your sender email in SES (sandbox: recipients must be verified too).

```bash
cp infra/terraform.tfvars.example infra/terraform.tfvars   # alert_email, ses_sender
terraform -chdir=infra init
terraform -chdir=infra apply
# create an analyst user and get a token
POOL=$(terraform -chdir=infra output -raw user_pool_id); CLIENT=$(terraform -chdir=infra output -raw user_pool_client_id)
aws cognito-idp admin-create-user --user-pool-id $POOL --username you@example.com --message-action SUPPRESS
aws cognito-idp admin-set-user-password --user-pool-id $POOL --username you@example.com --password '<strong password>' --permanent
TOKEN=$(aws cognito-idp initiate-auth --client-id $CLIENT --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=you@example.com,PASSWORD='<strong password>' --query AuthenticationResult.IdToken -o text)
API_BASE=$(terraform -chdir=infra output -raw api_base) API_TOKEN=$TOKEN .venv/bin/python scripts/e2e.py
```

Open `portal/index.html` locally and paste the API base and the token.

### 💸 Cost choices

| Service | Choice | Why |
|---------|--------|-----|
| Lambda, API Gateway HTTP API, SQS, SNS, DynamoDB on-demand | Serverless | Free tier, no idle cost |
| Vector index | S3 Vectors | Replaces OpenSearch Serverless (~USD 175+/month minimum) |
| Textract / Bedrock / Guardrails | Pay per use | Cents for a lab; SQS concurrency capped at 2 |
| API Gateway | 5 rps, burst 10 | Throttling limits accidental spend |
| Logs | 7-day retention | |
| S3 | 30-day lifecycle on documents | |
| Budget | USD 10/month | Email alerts at 50/80/100 % |

Set `enable_ai = false` to run the flow with AI mocks (zero AI cost), or `enable_s3vectors = false` to use the DynamoDB index.

### 🚫 Omitted on purpose (cost)

CloudFront + WAF + Shield, VPC + endpoints, Network Firewall, Transit Gateway, Direct Connect, internal ALB for the portal, OpenSearch Serverless, IAM Identity Center. A single Cognito user pool stands in for both identity providers.

## 🧹 3. Destroy everything

```bash
terraform -chdir=infra destroy
```

Buckets use `force_destroy`, so the destroy also removes documents and vectors.
