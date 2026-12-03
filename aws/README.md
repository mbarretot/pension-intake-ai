# 🏦 Pension Intake AI — AWS implementation

Lab implementation of the reference architecture ([logical](../docs/P1_Arquitectura_Logica_AWS.png) · [physical](../docs/P1_Arquitectura_Fisica_AWS.png) · editable [`.drawio`](../docs/)).

![Logical architecture](../docs/P1_Arquitectura_Logica_AWS.gif)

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

Two ways to run it, both from the terminal:

| Option | Where | Needs |
|--------|-------|-------|
| **A · Local** | Floci emulator on your machine | Docker (OrbStack or Docker Desktop), OpenTofu, Python 3.12 |
| **B · Real AWS** | Your own AWS account | AWS CLI with credentials, OpenTofu (or Terraform), Python 3.12 |

## 🧪 Option A · Run locally on Floci (real OpenTofu + real Lambdas)

Floci runs the Lambdas in containers, so this is a true end-to-end test of the IaC and the code. AI, EventBridge delivery and email use local stand-ins (`enable_ai=false`).

```bash
python3 -m venv .venv && .venv/bin/pip install boto3 pytest
.venv/bin/python -m pytest
scripts/floci.sh apply                       # builds the Lambda zip, local backend, local.tfvars
ID=$(scripts/floci.sh output -raw api_id)
API_BASE="http://localhost:4566/restapis/$ID/\$default/_user_request_" .venv/bin/python scripts/e2e.py
```

Clean up with `scripts/floci.sh destroy`. The wrapper points OpenTofu at Floci and keeps its state in `infra/local.tfstate` (separate `TF_DATA_DIR`), so it never mixes with a real AWS deployment.

## ☁️ Option B · Deploy to a real AWS account

Everything runs from your terminal with OpenTofu, using the credentials of your AWS CLI (`aws configure` or `AWS_PROFILE`); the state stays in `infra/terraform.tfstate` on your machine (gitignored). `terraform` works too.

Prerequisites: enable model access for Claude Haiku and Titan Embeddings v2 in Bedrock (us-east-1), and verify your sender email in SES (sandbox: recipients must be verified too).

```bash
cp infra/terraform.tfvars.example infra/terraform.tfvars   # alert_email, ses_sender
python3 scripts/build_lambda.py                            # infra/.build/src.zip (uploaded with infra/)
tofu -chdir=infra init
tofu -chdir=infra apply
# create an analyst user and get a token
POOL=$(tofu -chdir=infra output -raw user_pool_id); CLIENT=$(tofu -chdir=infra output -raw user_pool_client_id)
aws cognito-idp admin-create-user --user-pool-id $POOL --username you@example.com --message-action SUPPRESS
aws cognito-idp admin-set-user-password --user-pool-id $POOL --username you@example.com --password '<strong password>' --permanent
TOKEN=$(aws cognito-idp initiate-auth --client-id $CLIENT --auth-flow USER_PASSWORD_AUTH \
  --auth-parameters USERNAME=you@example.com,PASSWORD='<strong password>' --query AuthenticationResult.IdToken -o text)
API_BASE=$(tofu -chdir=infra output -raw api_base) API_TOKEN=$TOKEN .venv/bin/python scripts/e2e.py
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
| Budget | USD 10/month, whole account | Email alerts at 50/80/100 % (no tag filter: cost allocation tags need activation) |

Set `enable_ai = false` to run the flow with AI mocks (zero AI cost), or `enable_s3vectors = false` to use the DynamoDB index.

### 🚫 Omitted on purpose (cost)

CloudFront + WAF + Shield, VPC + endpoints, Network Firewall, Transit Gateway, Direct Connect, internal ALB for the portal, OpenSearch Serverless, IAM Identity Center. A single Cognito user pool stands in for both identity providers.

## 🧹 Destroy everything

```bash
python3 scripts/build_lambda.py                            # the config needs the zip even to destroy
tofu -chdir=infra destroy
```

Buckets use `force_destroy`, so the destroy also removes documents, vectors and the Cognito pool with its users.

Then remove what lives outside the state (with your own admin credentials, not the deployer's):

```bash
U=tramites-lab-deployer; P=arn:aws:iam::<account-id>:policy/tramites-lab-deployer
aws iam list-access-keys --user-name $U --query 'AccessKeyMetadata[].AccessKeyId' --output text \
  | xargs -n1 aws iam delete-access-key --user-name $U --access-key-id
aws iam detach-user-policy --user-name $U --policy-arn $P
aws iam delete-user --user-name $U && aws iam delete-policy --policy-arn $P
aws sesv2 delete-email-identity --email-identity <ses_sender>
```

The deployer policy lives in `infra/bootstrap/deployer-policy.json`.
