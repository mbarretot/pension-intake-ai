#!/usr/bin/env bash
# Fails if the cloud-agnostic parts of a project drifted between its Azure and AWS versions.
# Only adapters, entry points (function_app.py / handlers.py), bootstrap and infra may differ.
set -euo pipefail
cd "$(dirname "$0")/.."
SHARED=(
  src/tramites/domain.py src/tramites/ports.py src/tramites/api.py
  src/tramites/adapters/mock.py src/tramites/adapters/memory.py
  tests/test_domain.py tests/test_api.py
  scripts/e2e.py scripts/seed_demo.py portal/index.html
)
status=0
for azure in [0-9][0-9]-*-azure; do
  aws="${azure%-azure}-aws"
  [[ -d "$aws" ]] || continue
  for f in "${SHARED[@]}"; do
    if ! cmp -s "$azure/$f" "$aws/$f"; then echo "❌ drift: $f ($azure vs $aws)"; status=1; fi
  done
done
[[ $status -eq 0 ]] && echo "✅ Azure and AWS share the same domain, API contract, tests, scripts and portal"
exit $status
