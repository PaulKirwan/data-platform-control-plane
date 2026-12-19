#!/usr/bin/env bash
# Stop the control-plane reference stack. Pass --volumes to also remove its
# PostgreSQL volume (all control-plane metadata/audit history).
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${1:-}" = "--volumes" ]; then
  docker compose -f iac/compose.yaml down --remove-orphans --volumes
else
  docker compose -f iac/compose.yaml down --remove-orphans
fi
