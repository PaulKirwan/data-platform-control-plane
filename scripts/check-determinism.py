#!/usr/bin/env python3
"""Compile every declared target twice and byte-compare the outputs.

Deterministic: targets are processed in `(level, format, focus, output)` order.

Usage:
    python3 scripts/check-determinism.py --arch system.arch.yaml
"""

from __future__ import annotations

import argparse
import pathlib
import subprocess
import sys
import tempfile
from typing import Any

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMPILER = ROOT / "tools" / "d4_compile.py"


def targets(model: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(
        model.get("system", {}).get("render_targets", []) or [],
        key=lambda t: (t.get("zoom_level", 0), t.get("format", ""),
                       t.get("focus", ""), t.get("output", "")),
    )


def render(arch: pathlib.Path, target: dict[str, Any], out: pathlib.Path) -> int:
    command = [
        sys.executable, str(COMPILER), "render",
        "--arch", str(arch),
        "--target", target["format"],
        "--level", str(target["zoom_level"]),
        "--out", str(out),
    ]
    if target.get("focus"):
        command += ["--focus", target["focus"]]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode:
        sys.stderr.write(result.stderr)
    return result.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-determinism.py",
        description="Compile every target twice and compare bytes.",
    )
    parser.add_argument("--arch", required=True, help="sidecar path")
    args = parser.parse_args(argv)

    arch = pathlib.Path(args.arch).expanduser().resolve()
    if not arch.exists():
        print(f"error: sidecar not found: {arch}", file=sys.stderr)
        return 2
    try:
        model = yaml.safe_load(arch.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        print(f"error: cannot parse {arch}: {exc}", file=sys.stderr)
        return 2

    failed = False
    with tempfile.TemporaryDirectory(prefix="d4-determinism-") as tmp:
        tmpdir = pathlib.Path(tmp)
        for index, target in enumerate(targets(model)):
            a = tmpdir / f"{index}-a.out"
            b = tmpdir / f"{index}-b.out"
            if render(arch, target, a) or render(arch, target, b):
                print(f"FAIL {target['format']} L{target['zoom_level']} compile")
                failed = True
            elif a.read_bytes() != b.read_bytes():
                print(f"FAIL {target['format']} L{target['zoom_level']} differs")
                failed = True
            else:
                print(f"OK   {target['format']} L{target['zoom_level']}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
