#!/usr/bin/env bash
# Deploys code to the infrastructure created by Terraform (run from 01-tramites-ia-azure/).
set -euo pipefail
cd "$(dirname "$0")/.."
RG=$(terraform -chdir=infra output -raw resource_group)
FN=$(terraform -chdir=infra output -raw function_app_name)

echo "📦 Packaging functions..."
rm -f /tmp/tramites-func.zip
(cd src && zip -qr /tmp/tramites-func.zip . -x "local.settings*" "__pycache__/*" "*/__pycache__/*")

echo "🚀 Deploying to $FN (remote build)..."
az functionapp deployment source config-zip -g "$RG" -n "$FN" --src /tmp/tramites-func.zip --build-remote true

echo "🌐 Deploying analyst portal to Static Web App..."
npx -y @azure/static-web-apps-cli deploy ./portal \
  --deployment-token "$(terraform -chdir=infra output -raw swa_deployment_token)" --env production

echo "🔐 Storing the function key in APIM (named value func-key)..."
FKEY=$(az functionapp keys list -g "$RG" -n "$FN" --query functionKeys.default -o tsv)
az apim nv update -g "$RG" -n "$(terraform -chdir=infra output -raw apim_name)" --named-value-id func-key --value "$FKEY" -o none

echo "✅ Use these for the e2e test / portal (calls go through APIM):"
echo "API_BASE=$(terraform -chdir=infra output -raw apim_api_base)"
echo "APIM_KEY=$(terraform -chdir=infra output -raw apim_subscription_key)"
