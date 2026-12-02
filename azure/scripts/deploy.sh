#!/usr/bin/env bash
# Deploys code to the infrastructure created by OpenTofu/Terraform (run from 01-tramites-ia-azure/).
set -euo pipefail
cd "$(dirname "$0")/.."
TF=${TF:-tofu}   # OpenTofu by default; TF=terraform also works

# Read outputs from the state itself: Terrakube's remote backend does not serve
# the state-version-outputs API that `tofu output` uses.
STATE=$($TF -chdir=infra state pull)
out() { jq -r --arg k "$1" '.outputs[$k].value' <<<"$STATE"; }

RG=$(out resource_group)
FN=$(out function_app_name)

echo "📦 Packaging functions..."
ZIP=$(mktemp -d)/tramites-func.zip
(cd src && zip -qr "$ZIP" . -x "local.settings*" "__pycache__/*" "*/__pycache__/*")

echo "🚀 Deploying to $FN (remote build)..."
az functionapp deployment source config-zip -g "$RG" -n "$FN" --src "$ZIP" --build-remote true

echo "🌐 Deploying analyst portal to Static Web App..."
# The SWA deploy client is x86_64-only: on Apple Silicon without Rosetta, run it in an amd64 container.
if [[ "$(uname -sm)" == "Darwin arm64" ]] && ! /usr/bin/pgrep -q oahd; then
  docker run --rm --platform linux/amd64 -e SWA_CLI_DEPLOYMENT_TOKEN="$(out swa_deployment_token)" \
    -v "$PWD/portal:/portal:ro" node:20 npx -y @azure/static-web-apps-cli deploy /portal --env production
else
  npx -y @azure/static-web-apps-cli deploy ./portal --deployment-token "$(out swa_deployment_token)" --env production
fi

echo "🔐 Storing the function key in APIM (named value func-key)..."
FKEY=$(az functionapp keys list -g "$RG" -n "$FN" --query functionKeys.default -o tsv)
az apim nv update -g "$RG" -n "$(out apim_name)" --named-value-id func-key --value "$FKEY" -o none

echo "✅ Calls go through APIM:"
echo "API_BASE=$(out apim_api_base)"
echo "APIM_KEY: $TF -chdir=infra state pull | jq -r .outputs.apim_subscription_key.value"
