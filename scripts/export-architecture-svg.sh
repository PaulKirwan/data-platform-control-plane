#!/usr/bin/env bash
# Export every D4-generated .drawio architecture diagram to a static SVG.
#
# The D4 sidecar remains the source of truth; these SVGs are derived assets used
# by the documentation site in place of the Mermaid code blocks. Re-run this
# after `compile-all.py` whenever the sidecar changes.
#
# Requires draw.io desktop's CLI. Set DRAWIO to the executable if it is not on
# PATH (for example ~/.local/bin/drawio).
#
# The export deliberately keeps Draw.io's plain-text fallback (fonts are not
# embedded) so the same file is readable in browsers and in SVG tools that do
# not implement foreignObject/HTML labels.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
DRAWIO=${DRAWIO:-$(command -v drawio || true)}

if [ -z "$DRAWIO" ] || [ ! -x "$DRAWIO" ]; then
  echo "error: draw.io CLI not found; set DRAWIO=/path/to/drawio" >&2
  exit 2
fi

count=0
ARCH="${1:-$ROOT/docs/domains/delivery/control-plane/architecture}"
for source in "$ARCH"/*.drawio; do
  [ -e "$source" ] || continue
  output="${source%.drawio}.svg"
  echo "SVG  $(basename "$source") -> $(basename "$output")"
  # Keep the plain-text <text>/<tspan> fallback that Draw.io emits when fonts
  # are not embedded. --optimize-svg removes that fallback, so the SVG shows
  # empty boxes in Inkscape, Office, librsvg and other non-browser viewers.
  "$DRAWIO" --no-sandbox \
    --export --format svg --theme light --border 10 --size diagram \
    --embed-svg-fonts false \
    --output "$output" "$source" >/dev/null 2>&1
  python3 "$ROOT/scripts/finalize-architecture-svg.py" "$output" >/dev/null
  count=$((count + 1))
done

echo "SVG-EXPORT-OK files=$count"
