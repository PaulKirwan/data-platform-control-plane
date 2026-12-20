#!/usr/bin/env python3
"""Finalize a Draw.io SVG export for non-browser viewers.

Draw.io wraps every HTML label in an SVG ``<switch>`` with a plain
``<text>/<tspan>`` fallback.  That fallback is what Inkscape, Office, librsvg
and similar tools render, so the export keeps it (``--embed-svg-fonts false``)
instead of using ``--optimize-svg``.  Draw.io also appends a small
"Text is not SVG - cannot display" notice for those viewers; we remove it
because the fallback labels are present and the notice only adds noise at the
bottom of the canvas.

Usage:
    python3 scripts/finalize-architecture-svg.py docs/architecture/L3-agents.svg
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

NOTICE_RE = re.compile(
    r'<switch><g\s+requiredFeatures="[^"]*"\s*/>'
    r'<a\b[^>]*>\s*<text\b[^>]*>\s*Text is not SVG - cannot display\s*</text>'
    r'\s*</a></switch>',
    re.DOTALL,
)


def finalize(path: Path) -> tuple[int, int]:
    text = path.read_text(encoding="utf-8", errors="strict")
    fallback_count = text.count("<text")
    notice_count = len(NOTICE_RE.findall(text))
    if fallback_count == 0:
        raise SystemExit(
            f"error: {path} has no <text> fallback; export without --optimize-svg"
        )
    text = NOTICE_RE.sub("", text)
    if "Text is not SVG - cannot display" in text:
        raise SystemExit(f"error: {path} still contains the Draw.io export notice")
    path.write_text(text, encoding="utf-8")
    return notice_count, fallback_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg", nargs="+", type=Path)
    args = parser.parse_args()
    for path in args.svg:
        notices, fallbacks = finalize(path)
        print(
            f"SVG-FINALIZE-OK {path} "
            f"text_fallbacks={fallbacks} notices_removed={notices}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
