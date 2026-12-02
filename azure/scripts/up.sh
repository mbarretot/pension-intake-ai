#!/usr/bin/env bash
# One command: infrastructure + code + portal + APIM key + e2e test against Azure.
set -euo pipefail
cd "$(dirname "$0")/.."
az account show -o none 2>/dev/null || az login
terraform -chdir=infra init -input=false
terraform -chdir=infra apply -auto-approve
./scripts/deploy.sh
echo "⏳ Running e2e through APIM (first call may be slow: cold start)..."
API_BASE=$(terraform -chdir=infra output -raw apim_api_base) \
APIM_KEY=$(terraform -chdir=infra output -raw apim_subscription_key) \
.venv/bin/python scripts/e2e.py
echo "🌐 Portal: $(terraform -chdir=infra output -raw portal_url)"
