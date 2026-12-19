"""D4 semantic sidecar diff (v1.4).

Compares two validated `.arch.yaml` sidecars by stable ID. Output is sorted and
deterministic. Exit codes: 0 no diff, 1 diff, 2 validation/usage error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_governed import (  # noqa: E402
    GovernedError,
    emit_json,
    load_architecture,
)

KIND_ORDER = {
    "system": 0,
    "container": 1,
    "component": 2,
    "external": 3,
    "person": 4,
    "relationship": 5,
}


def flatten_model(model: Dict[str, Any]) -> Dict[Tuple[str, str], Dict[str, Any]]:
    system = model.get("system", {})
    entities: Dict[Tuple[str, str], Dict[str, Any]] = {}
    system_fields = {
        key: value for key, value in system.items()
        if key not in ("containers", "externals", "persons", "relationships")
    }
    system_fields["schema_version"] = model.get("schema_version")
    entities[("system", system.get("id", ""))] = system_fields
    for container in system.get("containers", []) or []:
        fields = {key: value for key, value in container.items()
                  if key != "components"}
        entities[("container", container["id"])] = fields
        for component in container.get("components", []) or []:
            entities[("component", component["id"])] = dict(component)
    for external in system.get("externals", []) or []:
        entities[("external", external["id"])] = dict(external)
    for person in system.get("persons", []) or []:
        entities[("person", person["id"])] = dict(person)
    for relationship in system.get("relationships", []) or []:
        entities[("relationship", relationship["id"])] = dict(relationship)
    return entities


def _jsonable(value: Any) -> Any:
    try:
        json.dumps(value)
        return value
    except (TypeError, ValueError):
        return repr(value)


def diff_models(before: Dict[str, Any],
                after: Dict[str, Any]) -> List[Dict[str, Any]]:
    old = flatten_model(before)
    new = flatten_model(after)
    changes: List[Dict[str, Any]] = []
    keys = sorted(
        set(old) | set(new),
        key=lambda key: (KIND_ORDER.get(key[0], 99), key[0], key[1]),
    )
    for key in keys:
        kind, entity_id = key
        if key not in old:
            changes.append({"change": "added", "kind": kind, "id": entity_id})
            continue
        if key not in new:
            changes.append({"change": "removed", "kind": kind, "id": entity_id})
            continue
        fields: Dict[str, Dict[str, Any]] = {}
        for field in sorted(set(old[key]) | set(new[key])):
            before_value = old[key].get(field)
            after_value = new[key].get(field)
            if before_value != after_value:
                fields[field] = {
                    "before": _jsonable(before_value),
                    "after": _jsonable(after_value),
                }
        if fields:
            changes.append({
                "change": "changed",
                "kind": kind,
                "id": entity_id,
                "fields": fields,
            })
    return changes


def summarize(changes: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    summary = {"added": 0, "removed": 0, "changed": 0}
    for change in changes:
        summary[change["change"]] += 1
    return summary


def _format_value(value: Any) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value, sort_keys=True, default=str)
    return str(value)


def render_text(before_path: str, after_path: str,
                changes: Sequence[Dict[str, Any]]) -> str:
    summary = summarize(changes)
    lines = [
        "D4 semantic diff",
        f"before: {before_path}",
        f"after:  {after_path}",
        f"added: {summary['added']}  removed: {summary['removed']}  "
        f"changed: {summary['changed']}",
        "",
    ]
    for change in changes:
        if change["change"] == "added":
            lines.append(f"+ {change['kind']} {change['id']}")
        elif change["change"] == "removed":
            lines.append(f"- {change['kind']} {change['id']}")
        else:
            lines.append(f"~ {change['kind']} {change['id']}")
            for field, values in change["fields"].items():
                lines.append(
                    f"    {field}: {_format_value(values['before'])} -> "
                    f"{_format_value(values['after'])}"
                )
    return "\n".join(lines) + "\n"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="d4_diff.py",
        description="Semantic diff of two D4 sidecars (v1.4)",
    )
    parser.add_argument("--version", action="version",
                        version="d4-diff/2.11.0")
    parser.add_argument("--before", required=True)
    parser.add_argument("--after", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        before = load_architecture(args.before)
        after = load_architecture(args.after)
    except GovernedError as exc:
        print(f"[{exc.code}] {exc.message}", file=sys.stderr)
        return 2

    changes = diff_models(before, after)
    summary = summarize(changes)
    payload = {
        "status": "diff" if changes else "clean",
        "before": str(args.before),
        "after": str(args.after),
        "summary": summary,
        "changes": changes,
    }
    if args.json:
        emit_json(payload, args.out)
    else:
        text = render_text(str(args.before), str(args.after), changes)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as handle:
                handle.write(text)
        else:
            print(text, end="")
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
