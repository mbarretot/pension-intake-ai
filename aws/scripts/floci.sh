#!/usr/bin/env bash
# Runs tofu against the local Floci emulator, keeping its state in
# infra/local.tfstate so it never mixes with a real AWS deployment.
# Usage: scripts/floci.sh apply | destroy | output -raw api_id | ...
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/build_lambda.py >/dev/null

override=infra/floci_override.tf
cat >"$override" <<'HCL'
terraform {
  backend "local" {
    path = "local.tfstate"
  }
}
HCL
trap 'rm -f "$override"' EXIT

export TF_DATA_DIR=.terraform-floci   # relative to infra/, separate from the cloud init
tofu -chdir=infra init -input=false >/dev/null
case "${1:-}" in
  plan | apply | destroy) cmd=$1; shift; tofu -chdir=infra "$cmd" -var-file=local.tfvars "$@" ;;
  *) tofu -chdir=infra "$@" ;;
esac
