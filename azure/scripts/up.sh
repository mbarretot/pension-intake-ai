#!/usr/bin/env bash
# One command: infrastructure + code + portal + APIM key + e2e test against Azure.
set -euo pipefail
cd "$(dirname "$0")/.."
TF=${TF:-tofu}   # OpenTofu by default; TF=terraform also works
az account show -o none 2>/dev/null || az login
$TF -chdir=infra init -input=false
$TF -chdir=infra apply -auto-approve
./scripts/deploy.sh
echo "⏳ Running e2e through APIM (first call may be slow: cold start)..."
API_BASE=$($TF -chdir=infra output -raw apim_api_base) \
APIM_KEY=$($TF -chdir=infra output -raw apim_subscription_key) \
.venv/bin/python scripts/e2e.py
echo "🌐 Portal: $($TF -chdir=infra output -raw portal_url)"
