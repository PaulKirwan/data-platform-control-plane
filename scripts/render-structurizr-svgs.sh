#!/usr/bin/env bash
# Render every D4 Structurizr DSL source under docs/domains/delivery/control-plane/architecture/ to SVGs for
# the documentation site's Structurizr tab.
#
# Each workspace is exported to PlantUML with the pinned Structurizr CLI image
# (Structurizr's own C4 styling, not the D4 theme), then rendered with the
# pinned PlantUML image. Output:
#   docs/domains/delivery/control-plane/architecture/structurizr-<stem>.svg       (workspace view)
#   docs/domains/delivery/control-plane/architecture/structurizr-<stem>-key.svg   (notation key/legend)
#
# Run after `compile-all.py` whenever a `.dsl` source changes.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ARCH="${1:-$ROOT/docs/domains/delivery/control-plane/architecture}"
STRUCTURIZR_IMAGE=${STRUCTURIZR_IMAGE:-structurizr/structurizr:2026.09.19}
PLANTUML_IMAGE=${PLANTUML_IMAGE:-plantuml/plantuml:1.2024.8}

if ! command -v docker >/dev/null 2>&1; then
  echo "error: docker not found; required for $STRUCTURIZR_IMAGE and $PLANTUML_IMAGE" >&2
  exit 2
fi

shopt -s nullglob
sources=("$ARCH"/*.dsl)
if [ "${#sources[@]}" -eq 0 ]; then
  echo "error: no .dsl sources found in $ARCH" >&2
  exit 2
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/d4-structurizr-svg.XXXXXX")
trap 'rm -rf "$work"' EXIT
staging="$work/staging"
mkdir -p "$staging"

render_names=()
for src in "${sources[@]}"; do
  stem=$(basename "$src" .dsl)
  ws="$work/ws-$stem"
  mkdir -p "$ws"
  cp "$src" "$ws/$stem.dsl"

  export_log="$ws/export.log"
  if ! docker run --rm \
    --user "$(id -u):$(id -g)" \
    -v "$ws":/usr/local/structurizr \
    "$STRUCTURIZR_IMAGE" export \
    -workspace "$stem.dsl" -output . -format plantuml \
    >"$export_log" 2>&1; then
    echo "error: Structurizr export failed for $stem ($STRUCTURIZR_IMAGE)" >&2
    cat "$export_log" >&2
    exit 1
  fi

  exported=("$ws"/structurizr-*.puml)
  if [ "${#exported[@]}" -eq 0 ]; then
    echo "error: Structurizr produced no PlantUML export for $stem" >&2
    cat "$export_log" >&2
    exit 1
  fi
  main=""
  key=""
  for file in "${exported[@]}"; do
    case "$file" in
      *-key.puml) key="$file" ;;
      *) main="$file" ;;
    esac
  done
  if [ -z "$main" ] || [ -z "$key" ]; then
    echo "error: Structurizr export for $stem lacks a view/key PlantUML pair" >&2
    ls -l "$ws" >&2
    cat "$export_log" >&2
    exit 1
  fi
  cp "$main" "$staging/$stem.structurizr.puml"
  cp "$key" "$staging/$stem.structurizr-key.puml"
  render_names+=("$stem.structurizr.puml" "$stem.structurizr-key.puml")
done

log="$work/plantuml.log"
if ! docker run --rm \
  --user "$(id -u):$(id -g)" \
  -v "$staging":/data \
  -w /data \
  "$PLANTUML_IMAGE" -tsvg -charset UTF-8 "${render_names[@]}" \
  >"$log" 2>&1; then
  echo "error: PlantUML render failed for Structurizr exports ($PLANTUML_IMAGE)" >&2
  cat "$log" >&2
  exit 1
fi

count=0
for src in "${sources[@]}"; do
  stem=$(basename "$src" .dsl)
  main_svg="$staging/$stem.structurizr.svg"
  key_svg="$staging/$stem.structurizr-key.svg"
  if [ ! -s "$main_svg" ] || [ ! -s "$key_svg" ]; then
    echo "error: PlantUML render missing for $stem Structurizr view/key" >&2
    cat "$log" >&2
    exit 1
  fi
  mv -f "$main_svg" "$ARCH/structurizr-$stem.svg"
  mv -f "$key_svg" "$ARCH/structurizr-$stem-key.svg"
  count=$((count + 1))
done

echo "STRUCTURIZR-SVG-EXPORT-OK views=$count files=$((count * 2)) structurizr=$STRUCTURIZR_IMAGE plantuml=$PLANTUML_IMAGE"
