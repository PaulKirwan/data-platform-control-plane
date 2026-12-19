#!/usr/bin/env python3
"""Check local links in repository Markdown/MDC files.

Deterministic: files and broken targets are reported in sorted order.

Usage:
    python3 scripts/check-doc-links.py [--root PATH] [--quiet]
"""

from __future__ import annotations

import argparse
import pathlib
import re
import sys
from typing import Iterable

SKIP_DIRS = {
    ".git", ".obsidian", "__pycache__", ".pytest_cache",
    "node_modules", ".venv", "dist", "build",
}
TEXT_SUFFIXES = {".md", ".mdc"}
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")


def markdown_lines(text: str) -> Iterable[str]:
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        yield INLINE_CODE_RE.sub("", line)


def local_files(root: pathlib.Path) -> list[pathlib.Path]:
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return sorted(files)


def check(root: pathlib.Path) -> list[tuple[pathlib.Path, str]]:
    broken: list[tuple[pathlib.Path, str]] = []
    for file in local_files(root):
        for line in markdown_lines(file.read_text(encoding="utf-8")):
            for target in LINK_RE.findall(line):
                target = target.strip()
                if target.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                path_part = target.split("#", 1)[0].strip("<>")
                if not path_part or "{{" in path_part:
                    continue
                resolved = (file.parent / path_part).resolve()
                if not resolved.exists():
                    broken.append((file.relative_to(root), target))
    return broken


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-doc-links.py",
        description="Check local Markdown/MDC links.",
    )
    parser.add_argument("--root", default=None,
                        help="repository root (default: parent of scripts/)")
    parser.add_argument("--quiet", action="store_true",
                        help="only print the summary")
    args = parser.parse_args(argv)

    root = pathlib.Path(args.root).resolve() if args.root else \
        pathlib.Path(__file__).resolve().parent.parent
    files = local_files(root)
    broken = check(root)
    if broken and not args.quiet:
        for file, target in sorted(broken, key=lambda item: (str(item[0]), item[1])):
            print(f"BROKEN {file}: {target}")
    print(f"checked {len(files)} files; broken links: {len(broken)}")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
