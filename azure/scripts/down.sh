#!/usr/bin/env bash
# Destroys every lab resource (and the resource group as a fallback).
set -euo pipefail
cd "$(dirname "$0")/.."
TF=${TF:-tofu}   # OpenTofu by default; TF=terraform also works
RG=$($TF -chdir=infra output -raw resource_group 2>/dev/null || true)
$TF -chdir=infra destroy -auto-approve
if [ -n "$RG" ] && az group exists -n "$RG" | grep -q true; then az group delete -n "$RG" --yes; fi
echo "🧹 Done. Check: az group list -o table"
