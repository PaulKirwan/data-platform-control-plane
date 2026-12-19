#!/usr/bin/env python3
"""Validate a Zensical site configuration against D4 render targets.

Checks that:
- Zensical `docs_dir` matches D4 `docs_dir`;
- every D4 Markdown page and architecture index is reachable from `nav`;
- every local nav entry resolves to an existing file.

Usage:
    python3 scripts/check-docs-nav.py \
      --arch system.arch.yaml \
      --config d4.config.yaml \
      --zensical zensical.toml
"""

from __future__ import annotations

import argparse
import pathlib
import sys
import tomllib
from typing import Any, Iterable

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

from d4_config import (  # noqa: E402
    DEFAULT_DOCS_DIR,
    ConfigError,
    discover_config,
    load_config,
    resolve_output_path,
)

D4_PAGE_FORMATS = {"markdown", "architecture-index"}


def flatten_nav(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from flatten_nav(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from flatten_nav(item)


def local_target(entry: str) -> str:
    target = entry.strip()
    if target.startswith(("http://", "https://", "#", "mailto:")):
        return ""
    return target.split("#", 1)[0].strip("<>")


def expected_pages(arch_paths: list[str], docs_dir: str,
                   project_root: pathlib.Path) -> set[str]:
    pages: set[str] = set()
    docs_root = (project_root / docs_dir).resolve()
    for arch_path in arch_paths:
        try:
            model = yaml.safe_load(
                pathlib.Path(arch_path).read_text(encoding="utf-8")
            )
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigError(f"cannot read {arch_path}: {exc}") from exc
        for target in (model or {}).get("system", {}).get("render_targets", []):
            if target.get("format") not in D4_PAGE_FORMATS:
                continue
            output = target.get("output")
            if not output:
                continue
            resolved = pathlib.Path(
                resolve_output_path(arch_path, output, docs_dir,
                                    str(project_root))
            ).resolve()
            try:
                pages.add(resolved.relative_to(docs_root).as_posix())
            except ValueError:
                raise ConfigError(
                    f"{output!r} resolves outside docs_dir {docs_dir!r}"
                ) from None
    return pages


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="check-docs-nav.py",
        description="Validate Zensical docs_dir and nav against D4 render targets.",
    )
    parser.add_argument("--arch", action="append", required=True,
                        help="sidecar path (repeatable)")
    parser.add_argument("--config", default=None,
                        help="path to d4.config.yaml (default: next to sidecar)")
    parser.add_argument("--zensical", default="zensical.toml",
                        help="path to zensical.toml")
    args = parser.parse_args(argv)

    arch_paths = [str(pathlib.Path(path).expanduser().resolve())
                  for path in args.arch]
    try:
        config_path = args.config
        if config_path is None:
            config_path = discover_config(arch_paths)
        config = load_config(config_path) if config_path else None
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    docs_dir = config.docs_dir if config else DEFAULT_DOCS_DIR
    project_root = config.path.parent if config else pathlib.Path(
        arch_paths[0]
    ).resolve().parent

    zensical_path = pathlib.Path(args.zensical).expanduser().resolve()
    if not zensical_path.is_file():
        print(f"error: Zensical config not found: {zensical_path}",
              file=sys.stderr)
        return 2
    try:
        zensical = tomllib.loads(zensical_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"error: cannot parse {zensical_path}: {exc}", file=sys.stderr)
        return 2

    project = zensical.get("project", {})
    z_docs = project.get("docs_dir", DEFAULT_DOCS_DIR)
    z_docs_path = pathlib.Path(z_docs)
    if not z_docs_path.is_absolute():
        z_docs_path = zensical_path.parent / z_docs_path
    z_docs_path = z_docs_path.resolve()
    d4_docs_path = (project_root / docs_dir).resolve()
    problems = 0
    if z_docs_path != d4_docs_path:
        print(
            f"FAIL docs_dir mismatch: zensical={z_docs_path} "
            f"d4={d4_docs_path}"
        )
        problems += 1

    try:
        pages = expected_pages(arch_paths, docs_dir, project_root)
    except ConfigError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    nav_entries = [entry for entry in flatten_nav(project.get("nav", []))
                   if local_target(entry)]
    nav_set = {local_target(entry) for entry in nav_entries}
    for page in sorted(pages):
        if page not in nav_set:
            print(f"FAIL D4 page missing from nav: {page}")
            problems += 1
    for entry in sorted(nav_set):
        resolved = (z_docs_path / entry).resolve()
        if not resolved.exists():
            print(f"FAIL nav entry does not resolve: {entry}")
            problems += 1

    if problems:
        print(f"{problems} problem(s)")
        return 1
    print(f"OK docs_dir={docs_dir} pages={len(pages)} nav={len(nav_set)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
