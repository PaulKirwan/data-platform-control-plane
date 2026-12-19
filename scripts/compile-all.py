#!/usr/bin/env python3
"""Compile every declared render target in a sidecar.

Deterministic: targets are processed in `(level, format, focus, output)` order.

Usage:
    python3 scripts/compile-all.py --arch system.arch.yaml
    python3 scripts/compile-all.py --arch system.arch.yaml --check
    python3 scripts/compile-all.py --arch system.arch.yaml --dry-run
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
sys.path.insert(0, str(ROOT / "tools"))

from d4_config import (  # noqa: E402
    DEFAULT_DOCS_DIR,
    ConfigError,
    discover_config,
    load_config,
    resolve_output_path,
)
from d4_views import (  # noqa: E402
    ViewError,
    discover_views,
    load_views,
    view_output_path,
)


def sorted_targets(model: dict[str, Any]) -> list[dict[str, Any]]:
    targets = model.get("system", {}).get("render_targets", []) or []
    return sorted(
        targets,
        key=lambda t: (t.get("zoom_level", 0), t.get("format", ""),
                       t.get("focus", ""), t.get("output", "")),
    )


def compile_target(arch: pathlib.Path, target: dict[str, Any], out: str,
                   dry_run: bool, config_path: str | None = None,
                   view_id: str | None = None,
                   views_path: str | None = None) -> int:
    command = [
        sys.executable, str(COMPILER), "render",
        "--arch", str(arch),
        "--target", target["format"],
        "--level", str(target["zoom_level"]),
        "--out", out,
    ]
    if config_path:
        command += ["--config", config_path]
    if target.get("focus"):
        command += ["--focus", target["focus"]]
    if view_id:
        command += ["--view", view_id]
    if views_path:
        command += ["--views", views_path]
    if dry_run:
        print("WOULD " + " ".join(command[2:]))
        return 0
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        sys.stderr.write(result.stderr)
        print(f"FAIL {target['format']} L{target['zoom_level']} -> {out}")
        return result.returncode
    print(f"OK   {target['format']} L{target['zoom_level']} -> {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="compile-all.py",
        description="Compile every declared render target.",
    )
    parser.add_argument("--arch", required=True, help="sidecar path")
    parser.add_argument("--config", default=None,
                        help="path to d4.config.yaml (default: next to sidecar)")
    parser.add_argument("--views", default=None,
                        help="path to d4.views.yaml (default: next to sidecar)")
    parser.add_argument("--check", action="store_true",
                        help="compile to a temp dir and compare with committed artifacts")
    parser.add_argument("--dry-run", action="store_true",
                        help="print commands without writing artifacts")
    args = parser.parse_args(argv)

    arch = pathlib.Path(args.arch).expanduser().resolve()
    if not arch.exists():
        print(f"error: sidecar not found: {arch}", file=sys.stderr)
        return 2
    try:
        config_path = args.config
        if config_path is None:
            config_path = discover_config([str(arch)])
        config = load_config(config_path) if config_path else None
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    docs_dir = config.docs_dir if config else DEFAULT_DOCS_DIR
    project_root = str(config.path.parent) if config else None
    try:
        views_path = args.views
        if views_path is None:
            views_path = discover_views([str(arch)])
        views = load_views(views_path) if views_path else None
    except ViewError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        model = yaml.safe_load(arch.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        print(f"error: cannot parse {arch}: {exc}", file=sys.stderr)
        return 2
    targets = sorted_targets(model)
    view_specs = views.for_sidecar(arch) if views else []
    if not targets and not view_specs:
        print(f"error: no render_targets or views in {arch}", file=sys.stderr)
        return 2

    jobs: list[dict[str, Any]] = []
    for target in targets:
        output = target.get("output")
        if not output:
            print(f"FAIL target: missing output", file=sys.stderr)
            return 2
        jobs.append({
            "arch": arch,
            "target": target,
            "output": output,
            "committed": pathlib.Path(
                resolve_output_path(str(arch), output, docs_dir, project_root)
            ),
            "view": None,
            "views": None,
        })
    for view in view_specs:
        jobs.append({
            "arch": view.sidecar,
            "target": {
                "format": view.format,
                "zoom_level": view.level,
                "focus": view.focus,
            },
            "output": view.output,
            "committed": pathlib.Path(
                view_output_path(view, docs_dir, project_root)
            ),
            "view": view.id,
            "views": str(views.path),
        })
    jobs.sort(key=lambda job: (
        job["target"].get("zoom_level", 0),
        job["target"].get("format", ""),
        job["target"].get("focus", "") or "",
        job["output"],
        job["view"] or "",
    ))

    config_arg = str(config_path) if config_path else None
    failed = False
    with tempfile.TemporaryDirectory(prefix="d4-compile-") as tmp:
        for index, job in enumerate(jobs):
            target = job["target"]
            output = job["output"]
            label = target["format"] + f" L{target['zoom_level']}"
            if job["view"]:
                label = f"{job['view']} ({label})"
            if args.check:
                temporary = pathlib.Path(tmp) / f"{index}.out"
                code = compile_target(
                    job["arch"], target, str(temporary), args.dry_run,
                    config_arg, job["view"], job["views"],
                )
                if code:
                    failed = True
                elif not job["committed"].exists():
                    print(f"STALE {label} -> {output} (missing)")
                    failed = True
                elif temporary.read_bytes() != job["committed"].read_bytes():
                    print(f"STALE {label} -> {output}")
                    failed = True
                else:
                    print(f"FRESH {label} -> {output}")
            else:
                code = compile_target(
                    job["arch"], target, str(job["committed"]), args.dry_run,
                    config_arg, job["view"], job["views"],
                )
                if code:
                    failed = True

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
