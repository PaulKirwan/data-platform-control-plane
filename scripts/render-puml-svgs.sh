#!/usr/bin/env bash
# Render every D4 PlantUML source under docs/domains/delivery/control-plane/architecture/ to an SVG for the
# documentation site's PlantUML tab.
#
# Output: docs/domains/delivery/control-plane/architecture/<stem>.puml.svg (distinct from the draw.io
# exports at docs/domains/delivery/control-plane/architecture/<stem>.svg, which remain the authoritative
# default rendered tab).
#
# Requires Docker and the pinned official PlantUML image. Run after
# `compile-all.py` whenever a `.puml` source changes.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ARCH="${1:-$ROOT/docs/domains/delivery/control-plane/architecture}"
PLANTUML_IMAGE=${PLANTUML_IMAGE:-plantuml/plantuml:1.2024.8}

if ! command -v docker >/dev/null 2>&1; then
  echo "error: docker not found; required for $PLANTUML_IMAGE" >&2
  exit 2
fi

shopt -s nullglob
sources=("$ARCH"/*.puml)
if [ "${#sources[@]}" -eq 0 ]; then
  echo "error: no .puml sources found in $ARCH" >&2
  exit 2
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/d4-puml-svg.XXXXXX")
trap 'rm -rf "$work"' EXIT

names=()
for src in "${sources[@]}"; do
  name=$(basename "$src")
  cp "$src" "$work/$name"
  names+=("$name")
done

log="$work/plantuml.log"
if ! docker run --rm \
  --user "$(id -u):$(id -g)" \
  -v "$work":/data \
  -w /data \
  "$PLANTUML_IMAGE" -tsvg -charset UTF-8 "${names[@]}" \
  >"$log" 2>&1; then
  echo "error: PlantUML render failed ($PLANTUML_IMAGE)" >&2
  cat "$log" >&2
  exit 1
fi

count=0
for src in "${sources[@]}"; do
  stem=$(basename "$src" .puml)
  rendered="$work/$stem.svg"
  if [ ! -s "$rendered" ]; then
    echo "error: PlantUML produced no SVG for $stem (see $log)" >&2
    cat "$log" >&2
    exit 1
  fi
  mv -f "$rendered" "$ARCH/$stem.puml.svg"
  count=$((count + 1))
done

echo "PUML-SVG-EXPORT-OK files=$count image=$PLANTUML_IMAGE"
