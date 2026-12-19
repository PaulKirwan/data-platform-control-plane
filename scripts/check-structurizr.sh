#!/usr/bin/env bash
# Validate Structurizr DSL artifacts with the official CLI in Docker.
#
# Usage:
#   scripts/check-structurizr.sh [file.dsl ...]
#   scripts/check-structurizr.sh --required
#
# Defaults to every examples/**/*.dsl file. Without Docker the check is skipped
# unless --required is passed.

set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IMAGE="${STRUCTURIZR_IMAGE:-structurizr/structurizr:2026.09.19}"
REQUIRED=0
FILES=()

for arg in "$@"; do
  case "$arg" in
    --required) REQUIRED=1 ;;
    *) FILES+=("$arg") ;;
  esac
done

if ! command -v docker >/dev/null 2>&1; then
  if [[ "$REQUIRED" -eq 1 ]]; then
    echo "FAIL Docker is required for Structurizr validation"
    exit 1
  fi
  echo "SKIP Structurizr validation (Docker unavailable)"
  exit 0
fi

if [[ "${#FILES[@]}" -eq 0 ]]; then
  while IFS= read -r file; do
    FILES+=("$file")
  done < <(find "$ROOT/examples" -name '*.dsl' -type f | sort)
fi

if [[ "${#FILES[@]}" -eq 0 ]]; then
  echo "No Structurizr artifacts found"
  exit 0
fi

FAILED=0
for file in "${FILES[@]}"; do
  absolute="$(realpath "$file")"
  relative="$(realpath --relative-to="$ROOT" "$absolute")"
  if docker run --rm -v "$ROOT:/workspace" -w /workspace \
      "$IMAGE" validate -w "$relative" >/dev/null 2>&1; then
    echo "OK   $relative"
  else
    echo "FAIL $relative"
    FAILED=1
  fi
done

exit "$FAILED"
