#!/usr/bin/env python3
"""D4 Multi-Target Compiler (tools/d4_compile.py), v2.11.0.

Implements docs/compiler.md and
specification.md §3–§5: deterministic rendering of `.arch.yaml` sidecars
into Mermaid, Draw.io, and PlantUML diagrams plus traceable tickets.

Exit codes: 0 success, 2 validation/usage, 3 unsupported target/level/focus,
4 I/O error.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
import xml.sax.saxutils as saxutils
from typing import Any, Dict, List, Optional, Sequence, Tuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from d4_config import (  # noqa: E402
    DEFAULT_DOCS_DIR,
    ConfigError,
    discover_config,
    load_config,
    resolve_output_path,
)
from d4_registry import RegistryError, load_registry  # noqa: E402
from d4_system_map import (  # noqa: E402
    build_system_map,
    render_system_map_mermaid,
)
from d4_views import (  # noqa: E402
    ViewError,
    discover_views,
    filter_model,
    load_views,
)
from d4_layout import (  # noqa: E402
    ACTOR_GLYPH_HEIGHT,
    ACTOR_GLYPH_WIDTH,
    Box,
    actor_label_band,
    layout_diagram,
)
from d4_theme import (  # noqa: E402
    DEFAULT_THEME,
    ThemeError,
    is_default_theme,
    load_resolved_theme,
    theme_support_warnings,
)

from d4_model import (  # noqa: E402
    DIAG_CODES,
    GENERATOR,
    ModelError,
    SCHEMA_VERSION,
    SUPPORTED_TARGETS,
    VERSION,
    Diag,
    apply_defaults,
    canonical_json,
    check_schema_version,
    collect_entities,
    edge_compact_label_lines,
    edge_label,
    edge_label_lines,
    is_cross_boundary,
    load_sidecar_file,
    model_sha256,
    node_label,
    EXTERNAL_TYPE_LABEL,
    node_parts,
    placeholder_count,
    provenance_header,
    render_view,
    sidecar_sha256,
    ticket_items,
    validate_model,
    validate_schema,
)

DEFAULT_SCHEMA = "schema/d4-arch.schema.json"

def _num(value: Any) -> str:
    return f"{float(value):g}"


def mermaid_classdefs(theme: Dict[str, Any]) -> List[tuple[str, str]]:
    palette = theme["palette"]
    typography = theme["typography"]
    suffix = ""
    family = typography.get("font_family") or []
    if family:
        suffix += f",font-family:{','.join(family)}"
    def node_style(key: str, cls: str, dash: str = "") -> tuple[str, str]:
        style = (
            f"fill:{palette[key]['fill']},stroke:{palette[key]['stroke']},"
            f"stroke-width:{_num(palette[key]['border_width'])}px"
            + (f",stroke-dasharray: {dash}" if dash else "")
            + f",color:{palette[key]['text']}{suffix}"
        )
        return cls, style
    return [
        node_style("system_boundary", "sysBoundary", "4 4"),
        node_style("container", "container"),
        node_style("datastore", "datastore"),
        node_style("queue", "queue"),
        node_style("cache", "cache"),
        node_style("component", "component"),
        node_style("external", "external"),
        node_style("person_internal", "personInternal"),
        node_style("person_external", "personExternal"),
        node_style("deprecated", "deprecated", "4 2"),
    ]

# ------------------------------------------------------------------- helpers


def esc(text: str) -> str:
    """Escape &, <, > for HTML-ish contexts."""
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def esc_attr(text: str) -> str:
    return saxutils.escape(text, {'"': "&quot;"})


def xml_attr(html_escaped: str) -> str:
    """Attribute-escape an already HTML-escaped label (only quotes remain raw)."""
    return html_escaped.replace('"', "&quot;")


def sanitize_alias(eid: str) -> str:
    alias = eid.replace(".", "_").replace("-", "_")
    if alias and alias[0].isdigit():
        alias = "N_" + alias
    return alias


def assign_aliases(ids: List[str]) -> Dict[str, str]:
    aliases: Dict[str, str] = {}
    used: Dict[str, int] = {}
    for eid in sorted(ids):
        base = sanitize_alias(eid)
        if base in used:
            used[base] += 1
            aliases[eid] = f"{base}_{used[base]}"
        else:
            used[base] = 1
            aliases[eid] = base
    return aliases


def html_label(entity: Dict[str, Any], escape: bool = True) -> str:
    parts = node_parts(entity)
    rendered: List[str] = []
    for role, text in parts:
        if escape:
            text = esc(text)
        if role in ("boundary", "id"):
            rendered.append(f"<code>{text}</code>")
        elif role == "title":
            rendered.append(f"<b>{text}</b>")
        elif role == "stereotype":
            rendered.append(f"<i>[{text}]</i>")
        else:  # standards — plain, emoji-prefixed (contract §6.2)
            rendered.append(f"🏷️ {text}")
    return "<br/>".join(rendered)


def visual_class(entity: Dict[str, Any]) -> str:
    kind = entity.get("kind")
    status = entity.get("status", "active")
    if status == "deprecated":
        return "deprecated"
    if kind == "SYS":
        return "sysBoundary"
    if kind == "CNT":
        return {"database": "datastore", "queue": "queue", "cache": "cache"}.get(
            entity.get("type", ""), "container")
    if kind == "CMP":
        return "component"
    if kind == "EXT":
        return "external"
    if kind == "PER":
        return "personExternal" if entity.get("type") == "external_person" else "personInternal"
    return "component"


def load_and_validate(arch_path: str, schema_path: Optional[str]) -> Tuple[Dict[str, Any], List[Diag]]:
    warnings: List[Diag] = []
    model = load_sidecar_file(arch_path)
    placeholders = placeholder_count(model)
    if placeholders:
        raise ModelError(Diag(
            DIAG_CODES["placeholder"], "error",
            f"{arch_path} still contains {placeholders} template placeholder(s); "
            "replace {{...}} values before compiling", arch_path))
    schema = schema_path or DEFAULT_SCHEMA
    if not os.path.isabs(schema):
        # repo-root relative: tools/ is directly below the repository root.
        repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        candidate = os.path.join(repo_root, schema)
        if os.path.exists(candidate):
            schema = candidate
    schema_diags = validate_schema(model, schema, arch_path)
    errors = [d for d in schema_diags if d.severity == "error"]
    if errors:
        raise ModelError(errors[0])
    warnings.extend(d for d in schema_diags if d.severity == "warning")
    warnings.extend(check_schema_version(model, arch_path))
    apply_defaults(model)
    # The per-sidecar compiler does not load the registry; accept syntactically
    # valid cross-system targets and omit those edges from per-sidecar views.
    model_diags = validate_model(model, arch_path, allow_cross_system=True)
    model_errors = [d for d in model_diags if d.severity == "error"]
    if model_errors:
        raise ModelError(model_errors[0])
    warnings.extend(d for d in model_diags if d.severity == "warning")
    return model, warnings


# ------------------------------------------------------------ adapter mermaid


def render_mermaid(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                   model: Dict[str, Any], level: int, focus: Optional[str],
                   theme: Optional[Dict[str, Any]] = None) -> str:
    theme = theme or DEFAULT_THEME
    sys_id = model["system"]["id"]
    all_ids = [n["id"] for n in nodes]
    aliases = assign_aliases(all_ids)
    sys_node = next((n for n in nodes if n["kind"] == "SYS"), None)

    lines: List[str] = []
    lines.append("flowchart TD")
    for name, style in mermaid_classdefs(theme):
        lines.append(f"  classDef {name} {style}")

    def boundary_label(entity: Dict[str, Any]) -> str:
        return f"[{entity['id']}] {entity.get('name', '')}"

    if level == 1:
        lines.append(f'  {aliases[sys_id]}["{esc(boundary_label(sys_node))}"]:::sysBoundary')
        for n in nodes:
            if n["kind"] != "SYS":
                lines.append(f'  {aliases[n["id"]]}["{html_label(n)}"]:::{visual_class(n)}')
    elif level == 2:
        contained = [n for n in nodes if n["kind"] == "CNT"]
        outside = [n for n in nodes if n["kind"] not in ("SYS", "CNT")]
        lines.append(f'  subgraph {aliases[sys_id]}["{esc(boundary_label(sys_node))}"]')
        for n in contained:
            lines.append(f'    {aliases[n["id"]]}["{html_label(n)}"]:::{visual_class(n)}')
        lines.append("  end")
        for n in outside:
            lines.append(f'  {aliases[n["id"]]}["{html_label(n)}"]:::{visual_class(n)}')
    else:  # level 3
        focus_node = next(n for n in nodes if n["id"] == focus)
        contained = [n for n in nodes if n["kind"] == "CMP"]
        outside = [n for n in nodes
                   if n["kind"] not in ("SYS", "CMP") and n["id"] != focus]
        lines.append(f'  subgraph {aliases[focus]}["{esc(boundary_label(focus_node))}"]')
        for n in contained:
            lines.append(f'    {aliases[n["id"]]}["{html_label(n)}"]:::{visual_class(n)}')
        lines.append("  end")
        for n in outside:
            lines.append(f'  {aliases[n["id"]]}["{html_label(n)}"]:::{visual_class(n)}')

    # class assignment for the boundary alias (L2/L3 subgraph styling)
    if level in (2, 3):
        boundary_id = sys_id if level == 2 else focus
        boundary_entity = (sys_node if level == 2
                           else next(n for n in nodes if n["id"] == focus))
        cls = "deprecated" if boundary_entity.get("status", "active") == "deprecated" else "sysBoundary"
        lines.append(f"  class {aliases[boundary_id]} {cls}")
        # classDef is not honoured on subgraph clusters; emit an explicit
        # `style` line so the boundary renders with the D4 palette
        # (review 049: grey cluster fill).
        style = theme["palette"]["system_boundary"]
        if cls == "deprecated":
            style = theme["palette"]["deprecated"]
        lines.append(
            f"  style {aliases[boundary_id]} fill:{style['fill']},"
            f"stroke:{style['stroke']},stroke-dasharray:4 4")

    edge_index = 0
    for edge in edges:
        arrow = "-->" if edge["sync"] else "-.->"
        label = "<br/>".join(esc(line) for line in edge_label_lines(edge))
        lines.append(
            f'  {aliases[edge["source"]]} {arrow}|"{label}"| {aliases[edge["target"]]}')
        if edge["cross_boundary"]:
            cross = theme["palette"]["cross_boundary"]
            lines.append(
                f"  linkStyle {edge_index} stroke:{cross['stroke']},"
                f"stroke-width:{_num(cross['width'])}px,color:{cross['text']}")
        edge_index += 1

    body = "\n".join(lines) + "\n"
    header = provenance_header(model, "mermaid", level, focus, theme=theme)
    return f"%% {header}\n{body}"


# ------------------------------------------------------------- adapter drawio


# Actor glyphs render at a fixed, draw.io-native size (contract §7.1);
# the full four-part label moves to a companion text cell that fills the
# rest of the actor slot (the layout reserves the label band), so the stick
# figure is never stretched and label text never overflows the slot.


def _drawio_shape_prefix(shape: str) -> str:
    return {
        "rounded_rectangle": "rounded=1;",
        "rectangle": "rounded=0;",
        "cylinder": "shape=cylinder3;boundedLbl=1;backgroundOutline=1;size=15;",
        "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;fixedSize=1;",
        "actor": ("shape=umlActor;verticalLabelPosition=bottom;"
                  "verticalAlign=top;outlineConnect=0;"),
        "boundary": "rounded=1;dashed=1;dashPattern=4 4;",
    }[shape]


def drawio_styles(theme: Dict[str, Any]) -> Dict[str, str]:
    palette = theme["palette"]
    shapes = theme["shapes"]
    suffix = ""
    family = theme["typography"].get("font_family") or []
    if family:
        suffix += f"fontFamily={','.join(family)};"
    suffix += f"fontSize={_num(theme['typography']['body_size'])};"

    def node(key: str, shape: str, include_width: bool = True) -> str:
        style = _drawio_shape_prefix(shape)
        style += (
            f"fillColor={palette[key]['fill']};"
            f"strokeColor={palette[key]['stroke']};"
        )
        if include_width:
            style += f"strokeWidth={_num(palette[key]['border_width'])};"
        style += f"fontColor={palette[key]['text']};{suffix}"
        return style

    def text(key: str) -> str:
        return (
            "text;html=1;whiteSpace=wrap;align=center;verticalAlign=top;"
            f"fontColor={palette[key]['text']};{suffix}"
        )

    styles = {
        "sysBoundary": (
            "rounded=1;dashed=1;dashPattern=4 4;"
            f"fillColor={palette['system_boundary']['fill']};"
            f"strokeColor={palette['system_boundary']['stroke']};"
            f"fontColor={palette['system_boundary']['text']};{suffix}"
        ),
        "container": node("container", shapes["container"]),
        "datastore": node("datastore", shapes["datastore"]),
        "queue": node("queue", shapes["queue"]),
        "cache": node("cache", shapes["cache"]),
        "component": node("component", shapes["component"]),
        "external": node("external", shapes["external"]),
        "personInternal": node("person_internal", shapes["person"]),
        "personExternal": node("person_external", shapes["person"]),
        "personInternalLabel": text("person_internal"),
        "personExternalLabel": text("person_external"),
        "deprecated": (
            "dashed=1;dashPattern=4 2;"
            f"fillColor={palette['deprecated']['fill']};"
            f"strokeColor={palette['deprecated']['stroke']};"
            f"fontColor={palette['deprecated']['text']};{suffix}"
        ),
    }
    return styles


def drawio_edge_label(edge: Dict[str, Any], max_chars: int = 36,
                      max_lines: int = 3,
                      max_action_chars: int = 72) -> str:
    return "<br>".join(edge_label_lines(
        edge, max_chars, max_lines, max_action_chars))


def drawio_full_label(edge: Dict[str, Any]) -> str:
    """Full label for the Draw.io tooltip; never truncated."""
    parts = ["[" + ",".join(edge["rel_ids"]) + "]"]
    if edge["cross_boundary"]:
        parts.append("🔒")
    parts.append("; ".join(edge["labels"]))
    if edge["protocols"]:
        parts.append(f"({'; '.join(edge['protocols'])})")
    return " ".join(part for part in parts if part)


def _path_point(points: Sequence[Tuple[int, int]], ratio: float) -> Tuple[float, float]:
    if not points:
        return 0.0, 0.0
    if len(points) == 1:
        return float(points[0][0]), float(points[0][1])
    lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1])
               for a, b in zip(points, points[1:])]
    total = sum(lengths)
    if total == 0:
        return float(points[0][0]), float(points[0][1])
    target = total * ratio
    walked = 0.0
    for (start, end), length in zip(zip(points, points[1:]), lengths):
        if walked + length >= target and length:
            part = (target - walked) / length
            return (start[0] + (end[0] - start[0]) * part,
                    start[1] + (end[1] - start[1]) * part)
        walked += length
    return float(points[-1][0]), float(points[-1][1])


def _path_segment(points: Sequence[Tuple[int, int]],
                  ratio: float) -> Tuple[float, float, int, int]:
    if len(points) < 2:
        point = _path_point(points, ratio)
        return point[0], point[1], 1, 0
    lengths = [abs(b[0] - a[0]) + abs(b[1] - a[1])
               for a, b in zip(points, points[1:])]
    total = sum(lengths)
    if total == 0:
        return float(points[0][0]), float(points[0][1]), 1, 0
    target = total * ratio
    walked = 0.0
    for (start, end), length in zip(zip(points, points[1:]), lengths):
        if walked + length >= target and length:
            part = (target - walked) / length
            x = start[0] + (end[0] - start[0]) * part
            y = start[1] + (end[1] - start[1]) * part
            dx = 1 if end[0] > start[0] else -1 if end[0] < start[0] else 0
            dy = 1 if end[1] > start[1] else -1 if end[1] < start[1] else 0
            return x, y, dx, dy
        walked += length
    return float(points[-1][0]), float(points[-1][1]), 1, 0


def _label_clears(cx: float, cy: float, width: float, height: float,
                  obstacles: Sequence[Any]) -> bool:
    left, top = cx - width / 2, cy - height / 2
    right, bottom = left + width, top + height
    return all(
        not (left < box.right and box.x < right
             and top < box.bottom and box.y < bottom)
        for box in obstacles
    )


def _route_segments(route) -> List[Tuple[int, int, int, int]]:
    points = [route.source_port, *route.points, route.target_port]
    return [
        (start[0], start[1], end[0], end[1])
        for start, end in zip(points, points[1:])
        if start != end
    ]


def _segments_near(route, segments: Sequence[Tuple[int, int, int, int]],
                   margin: float) -> List[Tuple[int, int, int, int]]:
    points = [route.source_port, *route.points, route.target_port]
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    left, right = min(xs) - margin, max(xs) + margin
    top, bottom = min(ys) - margin, max(ys) + margin
    nearby: List[Tuple[int, int, int, int]] = []
    for x1, y1, x2, y2 in segments:
        if max(x1, x2) < left or min(x1, x2) > right:
            continue
        if max(y1, y2) < top or min(y1, y2) > bottom:
            continue
        nearby.append((x1, y1, x2, y2))
    return nearby


def _label_clears_segments(cx: float, cy: float, width: float, height: float,
                           segments: Sequence[Tuple[int, int, int, int]],
                           margin: float = 6.0) -> bool:
    left, top = cx - width / 2 - margin, cy - height / 2 - margin
    right, bottom = cx + width / 2 + margin, cy + height / 2 + margin
    for x1, y1, x2, y2 in segments:
        if x1 == x2:
            if left < x1 < right:
                low, high = sorted((y1, y2))
                if low < bottom and high > top:
                    return False
        elif y1 == y2:
            if top < y1 < bottom:
                low, high = sorted((x1, x2))
                if low < right and high > left:
                    return False
        elif (min(x1, x2) < right and max(x1, x2) > left
              and min(y1, y2) < bottom and max(y1, y2) > top):
            return False
    return True


# Placement ladder rungs (v2.9, retuned v2.10): (label variant, offset cap in
# label heights). The standard range is ±2 label heights and the wide range
# ±4 (the review's suggested ~2 label heights, doubled at the low end to
# avoid compacting ordinary labels); the 8/16/24 rungs are escape rungs
# tried only when no rung within the wide cap finds a clear slot.
PLACEMENT_LADDER: Tuple[Tuple[str, float], ...] = (
    ("full", 2.0), ("compact", 2.0),
    ("full", 4.0), ("compact", 4.0),
    ("full", 8.0), ("compact", 8.0),
    ("full", 16.0), ("compact", 16.0),
    ("full", 24.0), ("compact", 24.0),
)


def _label_offsets(height: float, cap_heights: float) -> List[float]:
    """Perpendicular offsets within ``cap_heights`` label heights (v2.10).

    Candidates grow outwards from the path in fine steps (4 px or height/8)
    and are bounded by a multiple of the label height, so a bigger label
    never gets a proportionally larger search radius by accident.
    """
    cap = cap_heights * height
    step = max(4.0, height / 8.0)
    offsets = [0.0]
    index = 1
    while index * step <= cap + 1e-6:
        offsets.extend([-index * step, index * step])
        index += 1
    return offsets


def _label_ratio_candidates() -> List[float]:
    candidates = [0.5]
    for index in range(1, 51):
        candidates.extend([0.5 - index * 0.01, 0.5 + index * 0.01])
    return [ratio for ratio in candidates if 0.0 <= ratio <= 1.0]


def find_label_slot(route, layout, width: float, height: float,
                    placed: Sequence[Any] = (),
                    segments: Sequence[Tuple[int, int, int, int]] = (),
                    offset_cap: float = 8.0,
                    bounds: Any = None
                    ) -> Optional[Tuple[float, float, float]]:
    """Find a label slot clearing every node and placed label (budget-aware
    placement, v2.9).

    ``offset_cap`` bounds the perpendicular search in label heights (v2.10).
    Prefers slots that also clear nearby edge segments; returns None when
    no candidate clears nodes and placed labels at this label size and
    offset range, so the caller can retry with another label variant or
    range before degrading.
    """
    points = [route.source_port, *route.points, route.target_port]
    node_boxes = [node.box for node in layout.nodes.values()
                  if node.role != "boundary"]
    obstacles = node_boxes + list(placed)
    candidates = _label_ratio_candidates()
    offsets = _label_offsets(height, offset_cap)

    preferred = _search_label_slot(
        points, candidates, offsets, width, height, obstacles, segments,
        bounds)
    if preferred is not None:
        return preferred
    return _search_label_slot(
        points, candidates, offsets, width, height, obstacles, (), bounds)


def _label_in_bounds(cx: float, cy: float, width: float, height: float,
                     bounds: Any) -> bool:
    """True when the label box stays inside ``bounds`` (v2.10)."""
    return (cx - width / 2 >= bounds.x
            and cx + width / 2 <= bounds.x + bounds.width
            and cy - height / 2 >= bounds.y
            and cy + height / 2 <= bounds.y + bounds.height)


def _search_label_slot(points, candidates, offsets, width: float,
                       height: float, obstacles: Sequence[Any],
                       active_segments: Sequence[Any],
                       bounds: Any = None
                       ) -> Optional[Tuple[float, float, float]]:
    """Search path ratios and offsets for a label box clearing obstacles
    (and, when ``bounds`` is given, staying inside the content bounds)."""
    def fits(cx: float, cy: float) -> bool:
        if bounds is not None and not _label_in_bounds(
                cx, cy, width, height, bounds):
            return False
        return True

    for ratio in candidates:
        x, y, dx, dy = _path_segment(points, ratio)
        if dy == 0 and dx != 0:
            for offset in offsets:
                cy = y + offset
                if (fits(x, cy)
                        and _label_clears(x, cy, width, height, obstacles)
                        and _label_clears_segments(
                            x, cy, width, height, active_segments)):
                    return ratio, 0.0, offset
        elif dx == 0 and dy != 0:
            for offset in offsets:
                cx = x + offset
                if (fits(cx, y)
                        and _label_clears(cx, y, width, height, obstacles)
                        and _label_clears_segments(
                            cx, y, width, height, active_segments)):
                    return ratio, offset, 0.0
        else:
            for offset in offsets:
                if (fits(x + offset, y)
                        and _label_clears(x + offset, y, width, height,
                                          obstacles)
                        and _label_clears_segments(
                            x + offset, y, width, height, active_segments)):
                    return ratio, offset, 0.0
                if (fits(x, y + offset)
                        and _label_clears(x, y + offset, width, height,
                                          obstacles)
                        and _label_clears_segments(
                            x, y + offset, width, height, active_segments)):
                    return ratio, 0.0, offset
    return None


def choose_label_position(route, layout, width: float, height: float,
                          placed: Sequence[Any] = (),
                          segments: Sequence[Tuple[int, int, int, int]] = (),
                          offset_cap: float = 8.0,
                          avoid: Sequence[Any] = ()
                          ) -> Tuple[float, float, float, bool]:
    """Pick a path point and offset that clears nodes, labels, and edges.

    Returns ``(ratio, offset_x, offset_y, shared_anchor)``. The caller should
    prefer the budget-aware ladder over this last-resort wrapper: it first
    uses ``find_label_slot`` across label variants/offset ranges and only
    falls back here when nothing clears nodes and placed labels. ``avoid``
    boxes (for example the edge's endpoint nodes, v2.9.1) are preferred
    obstacles in the last-resort passes so degradation does not cover the
    edge's own endpoints while another clear-of-placed slot exists.
    """
    points = [route.source_port, *route.points, route.target_port]
    placed_boxes = list(placed)
    avoid_boxes = list(avoid)
    candidates = _label_ratio_candidates()
    offsets = _label_offsets(height, offset_cap)

    slot = find_label_slot(route, layout, width, height, placed, segments,
                           offset_cap)
    if slot is not None:
        return *slot, False

    # Last resort (v2.6.1, refined v2.9.1): never co-locate two labels on
    # one anchor. Prefer a slot that clears the placed labels plus the avoid
    # boxes (endpoint nodes), then placed labels alone, even if it must
    # cross another node; warn when even that is impossible.
    if avoid_boxes:
        preferred = _search_label_slot(
            points, candidates, offsets, width, height,
            placed_boxes + avoid_boxes, ())
        if preferred is not None:
            return *preferred, False
    shared = _search_label_slot(
        points, candidates, offsets, width, height, placed_boxes, ())
    if shared is not None:
        return *shared, False
    return 0.5, 0.0, 0.0, True


def _anatomy_active(theme: Dict[str, Any]) -> bool:
    """True when the theme sets the v2.11 anatomy tokens (id_size/id_text/
    label_align left) that switch Draw.io node labels to styled spans."""
    typo = theme.get("typography") or {}
    palette = theme.get("palette") or {}
    layout = theme.get("layout") or {}
    return bool(typo.get("id_size") is not None
                or palette.get("id_text") is not None
                or layout.get("label_align") == "left")


def drawio_html_label(entity: Dict[str, Any],
                      theme: Dict[str, Any]) -> str:
    """Draw.io node label HTML.

    Without anatomy tokens this is the shared HTML label (contract §6.2).
    With them the four parts become styled spans: a small muted monospace
    ID, the title at ``title_size``/``title_weight``, a muted stereotype and
    standards line — keeping the same four-part content invariant.
    """
    if not _anatomy_active(theme):
        return html_label(entity, escape=False).replace("<br/>", "<br>")
    typo = theme.get("typography") or {}
    palette = theme.get("palette") or {}
    cls = visual_class(entity)
    palette_key = {
        "sysBoundary": "system_boundary", "container": "container",
        "datastore": "datastore", "queue": "queue", "cache": "cache",
        "component": "component", "external": "external",
        "personInternal": "person_internal",
        "personExternal": "person_external", "deprecated": "deprecated",
    }.get(cls, "component")
    text_color = palette[palette_key]["text"]
    id_size = typo.get("id_size") or typo.get("code_size", 11)
    id_text = palette.get("id_text") or text_color
    title_size = typo.get("title_size", typo.get("body_size", 12))
    title_weight = typo.get("title_weight", 700)
    body = typo.get("body_size", 12)
    st_size = max(9.0, float(body) - 1)
    lines: List[str] = []
    for role, text in node_parts(entity):
        if role in ("boundary", "id"):
            lines.append(
                f'<span style="font-family:monospace;'
                f'font-size:{_num(id_size)}px;color:{id_text}">'
                f"{text}</span>")
        elif role == "title":
            lines.append(
                f'<span style="font-size:{_num(title_size)}px;'
                f'font-weight:{int(title_weight)}">{text}</span>')
        elif role == "stereotype":
            lines.append(
                f'<span style="font-size:{_num(st_size)}px;'
                f'color:{id_text}">[{text}]</span>')
        else:  # standards
            lines.append(
                f'<span style="font-size:{_num(id_size)}px;'
                f'color:{id_text}">🏷️ {text}</span>')
    return "<br>".join(lines)


def place_edge_label(route, layout,
                     full_lines: List[str], compact_lines: List[str],
                     placed_labels: Sequence[Any],
                     other_segments: Sequence[Tuple[int, int, int, int]],
                     body_scale: float,
                     avoid: Sequence[Any] = (),
                     bounds: Any = None
                     ) -> Tuple[List[str], float, float, float, bool]:
    """Budget-aware label placement ladder (v2.9, contract §7.3).

    Tries the ``PLACEMENT_LADDER`` rungs in order (v2.10: full then compact
    within ±1 label height, then ±2, then the wider escape rungs). Every
    rung guarantees clearance of all nodes and placed labels (and prefers
    edge-segment clearance). Only when all rungs fail does it fall back to
    the last-resort position and report ``degraded=True`` so the caller can
    warn.

    Returns ``(label_lines, ratio, offset_x, offset_y, degraded)``.
    """
    max_cap = max(cap for _, cap in PLACEMENT_LADDER)

    def slot(lines: List[str], cap: float):
        width = max(len(line) for line in lines) * 6.5 * body_scale
        height = len(lines) * 16 * body_scale
        max_shift = max(width, height) + cap * height + 8 * (height / 2 + 6) + 20
        nearby = _segments_near(route, other_segments, max_shift)
        # Prefer slots that stay inside the content bounds (v2.10) so labels
        # do not expand the published canvas when an in-bounds slot exists.
        found = find_label_slot(
            route, layout, width, height, placed_labels, nearby,
            offset_cap=cap, bounds=bounds)
        if found is None and bounds is not None:
            found = find_label_slot(
                route, layout, width, height, placed_labels, nearby,
                offset_cap=cap)
        return found, width, height, nearby

    for variant, cap in PLACEMENT_LADDER:
        lines = full_lines if variant == "full" else compact_lines
        found, _, _, _ = slot(lines, cap)
        if found is not None:
            return lines, found[0], found[1], found[2], False
    _, width, height, nearby = slot(compact_lines, max_cap)
    result = choose_label_position(
        route, layout, width, height, placed_labels, nearby,
        offset_cap=max_cap, avoid=avoid)
    return compact_lines, result[0], result[1], result[2], True


def _port_style_exact(box, point: Tuple[int, int], side: str,
                      prefix: str) -> str:
    if side == "top":
        x, y = (point[0] - box.x) / box.width, 0.0
    elif side == "bottom":
        x, y = (point[0] - box.x) / box.width, 1.0
    elif side == "left":
        x, y = 0.0, (point[1] - box.y) / box.height
    else:
        x, y = 1.0, (point[1] - box.y) / box.height
    x = min(1.0, max(0.0, x))
    y = min(1.0, max(0.0, y))
    return f"{prefix}X={x:.6f};{prefix}Y={y:.6f};"


def _glyph_port_style(glyph_box: Box, point: Tuple[int, int],
                      prefix: str) -> str:
    """Port fractions for fixed-size actor glyphs (contract §7.1).

    Fractions are relative to the glyph cell but intentionally NOT clamped to
    ``[0, 1]``: the referenced point is the original layout-box port and may
    lie outside the smaller glyph. Draw.io resolves such fractions to exact
    points because the style pins ``exitPerimeter=0``/``entryPerimeter=0``.
    """
    fx = (point[0] - glyph_box.x) / glyph_box.width
    fy = (point[1] - glyph_box.y) / glyph_box.height
    return f"{prefix}X={fx:.6f};{prefix}Y={fy:.6f};"


def render_drawio(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                  model: Dict[str, Any], level: int, focus: Optional[str],
                  theme: Optional[Dict[str, Any]] = None,
                  warnings: Optional[List[str]] = None) -> str:
    theme = theme or DEFAULT_THEME
    styles = drawio_styles(theme)
    sys_id = model["system"]["id"]
    header = provenance_header(model, "drawio", level, focus, theme=theme)
    sys_node = next((n for n in nodes if n["kind"] == "SYS"), None)
    if level == 3:
        boundary_id = f"b-{sanitize_alias(focus)}"
        boundary_entity = next(n for n in nodes if n["id"] == focus)
    elif level == 2:
        boundary_id = f"b-{sanitize_alias(sys_id)}"
        boundary_entity = sys_node
    else:
        boundary_id = None
        boundary_entity = None

    layout = layout_diagram(nodes, edges, level, focus, theme)
    body_scale = float((theme.get("typography") or {}).get(
        "body_size", 12) or 12) / 12.0

    cells: List[str] = []
    cells.append('        <mxCell id="0"/>')
    cells.append('        <mxCell id="1" parent="0"/>')

    if layout.boundary is not None and boundary_entity is not None:
        box = layout.boundary
        label = f"[{boundary_entity['id']}] {boundary_entity.get('name', '')}"
        style = styles["deprecated" if boundary_entity.get("status") == "deprecated"
                       else "sysBoundary"]
        cells.append(
            f'        <mxCell id="{boundary_id}" value="{esc_attr(label)}" '
            f'style="{style}html=1;whiteSpace=wrap;verticalAlign=top;" '
            f'vertex="1" parent="1">'
            f'<mxGeometry x="{box.x}" y="{box.y}" width="{box.width}" '
            f'height="{box.height}" as="geometry"/></mxCell>')

    glyph_boxes: Dict[str, Box] = {}

    def add_node(entity: Dict[str, Any], parent: str) -> None:
        node = layout.nodes[entity["id"]]
        box = node.box
        if parent != "1" and layout.boundary is not None:
            x = box.x - layout.boundary.x
            y = box.y - layout.boundary.y
        else:
            x, y = box.x, box.y
        cid = f"n-{sanitize_alias(entity['id'])}"
        cls = visual_class(entity)
        style = styles[cls] + "html=1;whiteSpace=wrap;"
        label = esc_attr(drawio_html_label(entity, theme))
        layout_tokens = theme.get("layout") or {}
        if layout_tokens.get("label_align") == "left":
            pad = layout_tokens.get("node_padding")
            pad = 8 if pad is None else pad
            style += (f"align=left;spacingLeft={_num(pad)};"
                      f"spacingRight={_num(pad)};")
        if (cls in ("personInternal", "personExternal")
                and theme["shapes"].get("person") == "actor"):
            # Fixed-size glyph (contract §7.1): horizontally centered,
            # top-aligned, never stretched to the layout box; the label cell
            # fills the rest of the slot, which the layout sized to hold the
            # full label without overflow.
            width = min(ACTOR_GLYPH_WIDTH, box.width)
            band = actor_label_band(entity)
            height = max(24, min(ACTOR_GLYPH_HEIGHT, box.height - band))
            glyph_x = x + (box.width - width) / 2
            if glyph_x == int(glyph_x):
                glyph_x = int(glyph_x)
            glyph_boxes[entity["id"]] = Box(
                box.x + (box.width - width) / 2, box.y, width, height)
            cells.append(
                f'        <mxCell id="{cid}" value="" style="{style}" '
                f'vertex="1" parent="{parent}">'
                f'<mxGeometry x="{glyph_x}" y="{y}" '
                f'width="{width}" height="{height}" as="geometry"/>'
                f"</mxCell>")
            actor_label_style = styles[cls + "Label"]
            if layout_tokens.get("label_align") == "left":
                pad = layout_tokens.get("node_padding")
                pad = 8 if pad is None else pad
                actor_label_style = actor_label_style.replace(
                    "align=center;",
                    f"align=left;spacingLeft={_num(pad)};"
                    f"spacingRight={_num(pad)};")
            cells.append(
                f'        <mxCell id="l-{sanitize_alias(entity["id"])}" '
                f'value="{label}" style="{actor_label_style}" '
                f'vertex="1" parent="{parent}">'
                f'<mxGeometry x="{x}" y="{y + height}" '
                f'width="{box.width}" height="{box.height - height}" '
                f'as="geometry"/></mxCell>')
            return
        cells.append(
            f'        <mxCell id="{cid}" value="{label}" style="{style}" '
            f'vertex="1" parent="{parent}">'
            f'<mxGeometry x="{x}" y="{y}" '
            f'width="{box.width}" height="{box.height}" as="geometry"/>'
            f"</mxCell>")

    contained: List[Dict[str, Any]] = []
    outside: List[Dict[str, Any]] = []
    for node in nodes:
        if boundary_entity is not None and node["id"] == boundary_entity["id"]:
            continue
        if level == 1:
            contained.append(node)
        elif node["kind"] == ("CNT" if level == 2 else "CMP"):
            contained.append(node)
        else:
            outside.append(node)

    for node in contained:
        add_node(node, "1" if level == 1 else boundary_id)
    for node in outside:
        add_node(node, "1")

    def cell_ref(endpoint: str) -> str:
        # The L3 focus container is rendered as a boundary cell (`b-`), not a
        # regular node (`n-`). Edges that touch the focus container must point
        # at the boundary cell or Draw.io has a dangling endpoint.
        if level == 3 and endpoint == focus:
            return boundary_id
        if level == 2 and endpoint == sys_id:
            return boundary_id
        return f"n-{sanitize_alias(endpoint)}"

    routes = {
        (route.source, route.target, route.rel_ids): route
        for route in layout.edges
    }
    segments_by_key = {
        key: _route_segments(route) for key, route in routes.items()
    }
    placed_labels: List[Box] = []
    layout_boxes = [node.box for node in layout.nodes.values()]
    label_bounds = None
    if layout_boxes:
        bx = min(box.x for box in layout_boxes)
        by = min(box.y for box in layout_boxes)
        label_bounds = Box(
            bx, by,
            max(box.right for box in layout_boxes) - bx,
            max(box.bottom for box in layout_boxes) - by,
        )
    label_placements: Dict[int, Tuple[List[str], float, float, float, bool]] = {}
    # Pre-place all edge labels (v2.10): labels are placed largest-first so
    # big aggregated labels claim the space near their edges before smaller
    # labels fill the gaps around them.
    label_inputs: List[Tuple[int, Dict[str, Any], Any, List[str], List[str]]] = []
    for index, edge in enumerate(edges):
        route_key = (edge["source"], edge["target"],
                     tuple(edge["rel_ids"]))
        max_chars = int(theme["layout"].get("label_max_chars", 36))
        full_lines = edge_label_lines(
            edge,
            max_chars=max_chars,
            max_lines=int(theme["layout"].get("label_max_lines", 3)),
            max_action_chars=int(
                theme["layout"].get("label_max_action_chars", 72)),
        )
        compact_lines = edge_compact_label_lines(edge, max_chars)
        label_inputs.append(
            (index, edge, routes.get(route_key), full_lines, compact_lines))
    placement_order = sorted(
        label_inputs,
        key=lambda item: (-len(item[3]),
                          -max(len(line) for line in item[3]),
                          item[0]),
    )
    for index, edge, route, full_lines, compact_lines in placement_order:
        if route is None:
            label_placements[index] = (full_lines, 0.5, 0.0, 0.0, False)
            continue
        route_key = (edge["source"], edge["target"], tuple(edge["rel_ids"]))
        other_segments = [
            segment
            for key, route_segments in segments_by_key.items()
            if key != route_key
            for segment in route_segments
        ]
        endpoint_boxes = [
            node.box for node in (layout.nodes.get(edge["source"]),
                                  layout.nodes.get(edge["target"]))
            if node is not None and node.role != "boundary"
        ]
        lines, position, dx, dy, degraded = place_edge_label(
            route, layout, full_lines, compact_lines, placed_labels,
            other_segments, body_scale, avoid=endpoint_boxes,
            bounds=label_bounds)
        label_placements[index] = (lines, position, dx, dy, degraded)
        path_points = [route.source_port, *route.points, route.target_port]
        center_x, center_y = _path_point(path_points, position)
        width = max(len(line) for line in lines) * 6.5 * body_scale
        height = len(lines) * 16 * body_scale
        placed_labels.append(Box(
            x=center_x + dx - width / 2 - 4,
            y=center_y + dy - height / 2 - 4,
            width=width + 8,
            height=height + 8,
        ))
    for index, edge in enumerate(edges):
        eid = "e-" + "-".join(edge["rel_ids"]).lower()
        routing = "orthogonalEdgeStyle" if theme["edges"]["routing"] == "orthogonal" else "none"
        rounded = 1 if theme["edges"]["rounded"] else 0
        edges_tokens = theme.get("edges") or {}
        label_bg = edges_tokens.get("label_background") or "#FFFFFF"
        style = f"edgeStyle={routing};rounded={rounded};html=1;whiteSpace=wrap;"
        style += f"labelBackgroundColor={label_bg};"
        family = theme["typography"].get("font_family") or []
        if family:
            style += f"fontFamily={','.join(family)};"
        style += f"fontSize={_num(theme['typography']['body_size'])};"
        if edges_tokens.get("stroke"):
            style += f"strokeColor={edges_tokens['stroke']};"
        if edges_tokens.get("width"):
            style += f"strokeWidth={_num(edges_tokens['width'])};"
        route_key = (edge["source"], edge["target"],
                     tuple(edge["rel_ids"]))
        route = routes.get(route_key)
        if route is not None:
            source_box = layout.nodes[edge["source"]].box
            target_box = layout.nodes[edge["target"]].box
            source_glyph = glyph_boxes.get(edge["source"])
            target_glyph = glyph_boxes.get(edge["target"])
            if source_glyph is not None:
                style += _glyph_port_style(
                    source_glyph, route.source_port, "exit")
            else:
                style += _port_style_exact(
                    source_box, route.source_port, route.source_side, "exit")
            if target_glyph is not None:
                style += _glyph_port_style(
                    target_glyph, route.target_port, "entry")
            else:
                style += _port_style_exact(
                    target_box, route.target_port, route.target_side, "entry")
            style += "exitPerimeter=0;entryPerimeter=0;"
        if edge["sync"]:
            if theme["edges"]["sync_arrow"] == "filled":
                style += "endArrow=block;endFill=1;"
            else:
                style += "endArrow=open;endFill=0;"
        else:
            style += "dashed=1;endArrow=open;endFill=0;"
            if not is_default_theme(theme):
                style += f"dashPattern={theme['edges']['async_dash']};"
        if edge["cross_boundary"]:
            cross = theme["palette"]["cross_boundary"]
            style += (f"strokeColor={cross['stroke']};"
                      f"strokeWidth={_num(cross['width'])};")
        if edge["status"] == "deprecated":
            dep = theme["palette"]["deprecated"]
            style += (f"dashed=1;strokeColor={dep['stroke']};"
                      f"fontColor={dep['text']};")
        label_lines, label_position, offset_x, offset_y, degraded = \
            label_placements[index]
        full_label = drawio_full_label(edge)
        if degraded and warnings is not None:
            warnings.append(
                "edge label placement found no clear slot at this "
                "theme's label budget and degraded to an overlapping "
                "anchor; the view is too dense for the theme (split "
                "the view or tighten the label budget)")
        label_html = "<br>".join(label_lines)
        label = esc_attr(label_html)
        geometry = '<mxGeometry relative="1" as="geometry"/>'
        if route is not None and route.points:
            points = "".join(
                f'<mxPoint x="{x}" y="{y}"/>' for x, y in route.points
            )
            geometry = (
                '<mxGeometry relative="1" as="geometry">'
                f'<Array as="points">{points}</Array>'
                "</mxGeometry>"
            )
        cells.append(
            f'        <mxCell id="{eid}" value="" style="{style}" '
            f'edge="1" parent="1" source="{cell_ref(edge["source"])}" '
            f'target="{cell_ref(edge["target"])}">'
            f'{geometry}</mxCell>')
        label_style = ("edgeLabel;html=1;align=center;verticalAlign=middle;"
                       f"resizable=0;points=[];labelBackgroundColor={label_bg};")
        if edges_tokens.get("label_border"):
            label_style += (f"labelBorderColor={edges_tokens['label_border']};"
                            "labelBorderWidth=1;")
        family = theme["typography"].get("font_family") or []
        if family:
            label_style += f"fontFamily={','.join(family)};"
        label_style += f"fontSize={_num(theme['typography']['body_size'])};"
        label_x = 2 * label_position - 1
        cells.append(
            f'        <mxCell id="{eid}-label" value="{label}" '
            f'tooltip="{esc_attr(full_label)}" '
            f'style="{label_style}" vertex="1" connectable="0" '
            f'parent="{eid}">'
            f'<mxGeometry x="{label_x:.4f}" relative="1" as="geometry">'
            f'<mxPoint x="{offset_x:.1f}" y="{offset_y:.1f}" as="offset"/>'
            f'</mxGeometry></mxCell>')

    background_attr = ""
    if theme["canvas"].get("background"):
        background_attr = f' background="{theme["canvas"]["background"]}"'
    body = "\n".join(cells)
    return (
        f'<mxfile host="d4" agent="{GENERATOR}" version="24.0.0">\n'
        f'  <!-- {header} -->\n'
        f'  <diagram id="d4" name="[{model["system"]["id"]}] L{level}">\n'
        f'    <mxGraphModel dx="1200" dy="800"{background_attr} grid="1" gridSize="10" guides="1"\n'
        f'                  tooltips="1" connect="1" arrows="1" fold="1" page="1"\n'
        f'                  pageScale="1" pageWidth="1169" pageHeight="827" math="0" shadow="0">\n'
        f"      <root>\n{body}\n      </root>\n"
        f"    </mxGraphModel>\n  </diagram>\n</mxfile>\n"
    )


# ------------------------------------------------------------ adapter plantuml

def plantuml_tag_block(theme: Dict[str, Any]) -> str:
    palette = theme["palette"]
    shapes = theme["shapes"]

    def element(tag: str, key: str, shape: str = "") -> str:
        style = palette[key]
        suffix = f", $shape={shape}" if shape else ""
        return (f'AddElementTag("{tag}", $bgColor="{style["fill"]}", '
                f'$borderColor="{style["stroke"]}", $fontColor="{style["text"]}"'
                f"{suffix})")

    lines = [
        element("d4_system", "system_boundary"),
        element("d4_container", "container"),
        element("d4_db", "datastore",
                "Cylinder()" if shapes["datastore"] == "cylinder" else ""),
        element("d4_queue", "queue",
                "Queue()" if shapes["queue"] == "hexagon" else ""),
        element("d4_cache", "cache",
                "Cylinder()" if shapes["cache"] == "cylinder" else ""),
        element("d4_component", "component"),
        element("d4_ext", "external"),
        element("d4_person_internal", "person_internal"),
        element("d4_person_external", "person_external"),
        element("d4_deprecated", "deprecated")[:-1] + ", $borderStyle=DashedLine())",
        'AddRelTag("async", $lineStyle=DashedLine())',
        (f'AddRelTag("cross_boundary", $lineColor="{palette["cross_boundary"]["stroke"]}", '
         f'$textColor="{palette["cross_boundary"]["text"]}", '
         f'$lineThickness={_num(palette["cross_boundary"]["width"])})'),
        (f'AddRelTag("deprecated", $lineColor="{palette["deprecated"]["stroke"]}", '
         f'$textColor="{palette["deprecated"]["text"]}", $lineStyle=DashedLine())'),
    ]
    family = theme["typography"].get("font_family") or []
    if family:
        lines.append(f"skinparam defaultFontName {family[0]}")
        # Relationship labels do not inherit defaultFontName in C4 renders
        # (review 049: serif edge labels); set the arrow font explicitly.
        lines.append(f"skinparam ArrowFontName {family[0]}")
    lines.append(f"skinparam defaultFontSize {_num(theme['typography']['body_size'])}")
    lines.append(f"skinparam backgroundColor {theme['canvas']['background']}")
    # Tag ids are internal styling hooks (contract §8.1); hide the tag
    # stereotype so `d4_ext`-style ids never render as element text.
    lines.append("hide stereotype")
    return "\n".join(lines)


def plantuml_label(entity: Dict[str, Any]) -> str:
    """Four-part label anatomy via PlantUML creole (contract §8.2).

    Same parts as the Draw.io anatomy (§4.2): ID, bold title with the
    lifecycle suffix, italic stereotype, standards line.
    """
    parts = node_parts(entity)
    lines: List[str] = []
    for role, text in parts:
        if role in ("boundary", "id"):
            lines.append(text)
        elif role == "title":
            lines.append(f"**{text}**")
        elif role == "stereotype":
            lines.append(f"//{text}//")
        else:  # standards — plain, emoji-prefixed (contract §6.2)
            lines.append(f"🏷️ {text}")
    # PlantUML quoted strings need the literal `\n` escape, not a raw
    # newline, so the label stays on one source line.
    return "\\n".join(lines)


def plantuml_tech(entity: Dict[str, Any]) -> str:
    # The type/technology now lives in the label's stereotype line (see
    # plantuml_label); the C4 tech param stays empty so no raw enum renders.
    return ""


def plantuml_desc(entity: Dict[str, Any]) -> str:
    # Standards render in the label's standards line (see plantuml_label);
    # the C4 description param stays empty to avoid duplication.
    return ""


def system_boundary_tag(entity: Dict[str, Any]) -> str:
    """Tag a system/focus boundary with the D4 boundary palette."""
    if entity.get("status", "active") == "deprecated":
        return ', $tags="d4_deprecated"'
    return ', $tags="d4_system"'


def render_plantuml(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                    model: Dict[str, Any], level: int, focus: Optional[str],
                    theme: Optional[Dict[str, Any]] = None) -> str:
    theme = theme or DEFAULT_THEME
    sys_id = model["system"]["id"]
    entities = {n["id"]: n for n in nodes}
    aliases = assign_aliases([n["id"] for n in nodes])
    header = provenance_header(model, "plantuml", level, focus, theme=theme)
    include = "<C4/C4_Container>" if level in (1, 2) else "<C4/C4_Component>"

    lines: List[str] = ["@startuml", f"!include {include}", "", plantuml_tag_block(theme), ""]

    def tag_for(entity: Dict[str, Any]) -> str:
        if entity.get("status") == "deprecated":
            return "d4_deprecated"
        kind = entity.get("kind")
        if kind == "SYS":
            return ""
        if kind == "CNT":
            return {"database": "d4_db", "queue": "d4_queue", "cache": "d4_cache"}.get(
                entity.get("type", ""), "d4_container")
        if kind == "CMP":
            return "d4_component"
        if kind == "EXT":
            return "d4_ext"
        if kind == "PER":
            return "d4_person_external" if entity.get("type") == "external_person" \
                else "d4_person_internal"
        return ""

    def person_macro(entity: Dict[str, Any]) -> str:
        return "Person_Ext" if entity.get("type") == "external_person" else "Person"

    def node_decl(entity: Dict[str, Any]) -> List[str]:
        eid = entity["id"]
        alias = aliases[eid]
        tag = tag_for(entity)
        tags = f', $tags="{tag}"' if tag else ""
        kind = entity.get("kind")
        out: List[str] = []
        if kind == "SYS":
            if level == 1:
                out.append(f'System({alias}, "[{eid}] {entity["name"]}"{tags})')
            return out
        if kind == "EXT":
            out.append(f'System_Ext({alias}, "{plantuml_label(entity)}", '
                       f'"{plantuml_tech(entity)}"{tags})')
            return out
        if kind == "PER":
            out.append(f'{person_macro(entity)}({alias}, "{plantuml_label(entity)}"{tags})')
            return out
        tech = plantuml_tech(entity)
        desc = plantuml_desc(entity)
        desc_part = f', "{desc}"' if desc else ""
        if kind == "CNT":
            if level == 1:
                out.append(f'System({alias}, "{plantuml_label(entity)}", "{tech}"{desc_part}{tags})')
            elif level == 2:
                macro = {"database": "ContainerDb", "queue": "ContainerQueue"}.get(
                    entity.get("type", ""), "Container")
                out.append(f'{macro}({alias}, "{plantuml_label(entity)}", "{tech}"{desc_part}{tags})')
            else:  # L3 collapsed sibling
                out.append(f'Container({alias}, "{plantuml_label(entity)}", "{tech}"{desc_part}{tags})')
        elif kind == "CMP":
            out.append(f'Component({alias}, "{plantuml_label(entity)}", "{tech}"{desc_part}{tags})')
        return out

    if level == 1:
        sys_node = next(n for n in nodes if n["kind"] == "SYS")
        lines.append(
            f'System({aliases[sys_id]}, "[{sys_id}] {sys_node["name"]}"'
            f'{system_boundary_tag(sys_node)})')
        for n in nodes:
            if n["kind"] != "SYS":
                lines.extend(node_decl(n))
    elif level == 2:
        sys_node = next(n for n in nodes if n["kind"] == "SYS")
        cnts = [n for n in nodes if n["kind"] == "CNT"]
        others = [n for n in nodes if n["kind"] not in ("SYS", "CNT")]
        boundary_tag = system_boundary_tag(sys_node)
        lines.append(
            f'System_Boundary({aliases[sys_id]}, "[{sys_id}] '
            f'{sys_node["name"]}"{boundary_tag}) {{')
        for n in cnts:
            out = node_decl(n)
            for line in out:
                lines.append(f"  {line}")
        lines.append("}")
        for n in others:
            lines.extend(node_decl(n))
    else:
        focus_node = next(n for n in nodes if n["id"] == focus)
        cmps = [n for n in nodes if n["kind"] == "CMP"]
        others = [n for n in nodes
                  if n["kind"] not in ("SYS", "CMP") and n["id"] != focus]
        boundary_tag = system_boundary_tag(focus_node)
        lines.append(
            f'Container_Boundary({aliases[focus]}, "[{focus}] '
            f'{focus_node["name"]}"{boundary_tag}) {{')
        for n in cmps:
            out = node_decl(n)
            for line in out:
                lines.append(f"  {line}")
        lines.append("}")
        for n in others:
            lines.extend(node_decl(n))

    lines.append("")
    for edge in edges:
        tags = []
        if not edge["sync"]:
            tags.append("async")
        if edge["cross_boundary"]:
            tags.append("cross_boundary")
        if edge["status"] == "deprecated":
            tags.append("deprecated")
        tag_part = f', $tags="{", ".join(tags)}"' if tags else ""
        label = "\\n".join(edge_label_lines(edge))
        proto = edge["protocols"][0] if edge["protocols"] else ""
        lines.append(f'Rel({aliases[edge["source"]]}, {aliases[edge["target"]]}, '
                     f'"{label}", "{proto}"{tag_part})')

    # Close the diagram explicitly: PlantUML CLI/server rendering rejects
    # files without `@enduml` ("No diagram found"), and contract §8.1 shows
    # the closing tag.
    lines.append("@enduml")

    body = "\n".join(lines) + "\n"
    return f"' {header}\n{body}"


# -------------------------------------------------------- adapter structurizr


def dsl_text(value: Any) -> str:
    """Quote a Structurizr DSL string and flatten newlines."""
    return json.dumps(" ".join(str(value).split()), ensure_ascii=False)


def structurizr_label(entity: Dict[str, Any]) -> str:
    label = f"[{entity['id']}] {entity.get('name', '')}"
    status = entity.get("status", "active")
    if status == "planned":
        label += " (planned)"
    elif status == "deprecated":
        label += " (deprecated)"
    return label


def structurizr_description(entity: Dict[str, Any]) -> str:
    # Sidecar description prose renders inside every Structurizr element
    # (review 049); the D4 label anatomy already carries the stereotype, so
    # elements declare an empty description and the prose stays in the
    # markdown page's node notes (contract §9).
    return ""


def structurizr_technology(entity: Dict[str, Any]) -> str:
    kind = entity.get("kind")
    if kind in ("EXT", "PER"):
        return entity.get("type", "")
    tech = entity.get("tech_stack") or []
    base = entity.get("type", "")
    return f"{base}; {', '.join(tech)}" if tech else base


def structurizr_tags(entity: Dict[str, Any]) -> str:
    tags: List[str] = []
    kind = entity.get("kind")
    if kind == "SYS":
        tags.append("d4-system")
    elif kind == "CNT":
        tags.append("d4-container")
        if entity.get("type") in ("database", "queue", "cache"):
            tags.append(f"d4-{entity['type']}")
    elif kind == "CMP":
        tags.append("d4-component")
    elif kind == "EXT":
        tags.extend(["d4-external", "External"])
    elif kind == "PER":
        if entity.get("type") == "external_person":
            tags.extend(["d4-person-external", "External"])
        else:
            tags.append("d4-person-internal")
    if entity.get("status") == "deprecated":
        tags.append("d4-deprecated")
    return ",".join(tags)


def render_structurizr(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                       model: Dict[str, Any], level: int, focus: Optional[str],
                       theme: Optional[Dict[str, Any]] = None) -> str:
    theme = theme or DEFAULT_THEME
    sys_id = model["system"]["id"]
    sys_node = next((n for n in nodes if n["kind"] == "SYS"), None)
    if sys_node is None:
        sys_node = {"id": sys_id, "kind": "SYS", **model["system"]}
    aliases = assign_aliases(sorted({n["id"] for n in nodes} | {sys_id}))
    header = provenance_header(model, "structurizr", level, focus, theme=theme)

    containers = [n for n in nodes if n["kind"] == "CNT"]
    components = [n for n in nodes if n["kind"] == "CMP"]
    outside = [n for n in nodes if n["kind"] in ("EXT", "PER")]

    lines: List[str] = [
        f"// {header}",
        f"workspace {dsl_text('D4 — ' + sys_node.get('name', sys_id))} "
        f"{dsl_text('Generated by ' + GENERATOR)} {{",
        "  model {",
    ]

    sys_label = structurizr_label(sys_node) if level < 3 else sys_node.get("name", sys_id)
    if level == 1:
        lines.append(
            f"    {aliases[sys_id]} = softwareSystem {dsl_text(sys_label)} "
            f"{dsl_text(structurizr_description(sys_node))} "
            f"{dsl_text(structurizr_tags(sys_node))}"
        )
    else:
        lines.append(
            f"    {aliases[sys_id]} = softwareSystem {dsl_text(sys_label)} "
            f"{dsl_text(structurizr_description(sys_node))} "
            f"{dsl_text(structurizr_tags(sys_node))} {{"
        )
        for container in containers:
            alias = aliases[container["id"]]
            declaration = (
                f"{alias} = container {dsl_text(structurizr_label(container))} "
                f"{dsl_text(structurizr_description(container))} "
                f"{dsl_text(structurizr_technology(container))} "
                f"{dsl_text(structurizr_tags(container))}"
            )
            if level == 3 and container["id"] == focus:
                lines.append(f"      {declaration} {{")
                for component in components:
                    lines.append(
                        f"        {aliases[component['id']]} = component "
                        f"{dsl_text(structurizr_label(component))} "
                        f"{dsl_text(structurizr_description(component))} "
                        f"{dsl_text(structurizr_technology(component))} "
                        f"{dsl_text(structurizr_tags(component))}"
                    )
                lines.append("      }")
            else:
                lines.append(f"      {declaration}")
        lines.append("    }")

    for node in outside:
        alias = aliases[node["id"]]
        if node["kind"] == "EXT":
            lines.append(
                f"    {alias} = softwareSystem {dsl_text(structurizr_label(node))} "
                f"{dsl_text(structurizr_description(node))} "
                f"{dsl_text(structurizr_tags(node))}"
            )
        else:
            lines.append(
                f"    {alias} = person {dsl_text(structurizr_label(node))} "
                f"{dsl_text(structurizr_description(node))} "
                f"{dsl_text(structurizr_tags(node))}"
            )

    for edge in edges:
        tags = ["d4"]
        if not edge["sync"]:
            tags.append("async")
        if edge["cross_boundary"]:
            tags.append("cross_boundary")
        if edge["status"] == "deprecated":
            tags.append("deprecated")
        protocol = "; ".join(edge["protocols"])
        truncated = " ".join(edge_label_lines(edge))
        lines.append(
            f"    {aliases[edge['source']]} -> {aliases[edge['target']]} "
            f"{dsl_text(truncated)} {dsl_text(protocol)} {dsl_text(','.join(tags))}"
        )

    lines.append("  }")
    lines.append("  views {")

    if level == 1:
        view_line = f'    systemContext {aliases[sys_id]} "L1" {{'
    elif level == 2:
        view_line = f'    container {aliases[sys_id]} "L2" {{'
    else:
        view_line = f'    component {aliases[focus]} "L3" {{'
    lines.extend([
        view_line,
        "      include *",
        "      autoLayout tb",
        "    }",
        "    styles {",
    ])
    palette = theme["palette"]
    shapes = theme["shapes"]
    shape_names = {
        "rounded_rectangle": "RoundedBox",
        "rectangle": "Box",
        "cylinder": "Cylinder",
        "hexagon": "Hexagon",
        "component": "Component",
        "actor": "Person",
        "boundary": "RoundedBox",
    }

    def element_style(key: str, shape: str, dashed_border: bool = False) -> list[str]:
        style = [
            f'background "{palette[key]["fill"]}"',
            f'color "{palette[key]["text"]}"',
            f'stroke "{palette[key]["stroke"]}"',
        ]
        if dashed_border:
            style.append("border dashed")
        if shape:
            style.append(f"shape {shape_names[shape]}")
        return style

    style_blocks = [
        ("d4-system", element_style("system_boundary", shapes["system_boundary"], True)),
        ("d4-container", element_style("container", shapes["container"])),
        ("d4-database", element_style("datastore", shapes["datastore"])),
        ("d4-queue", element_style("queue", shapes["queue"])),
        ("d4-cache", element_style("cache", shapes["cache"])),
        # Structurizr's Component shape is the semantic choice regardless of the
        # rectangle/rounded-rectangle token used by the other adapters.
        ("d4-component", element_style("component", "component")),
        ("d4-external", element_style("external", shapes["external"])),
        ("d4-person-external", element_style("person_external", shapes["person"])),
        ("d4-person-internal", element_style("person_internal", shapes["person"])),
        ("d4-deprecated", element_style("deprecated", "", True)),
    ]
    for tag, properties in style_blocks:
        lines.append(f'      element "{tag}" {{')
        for prop in properties:
            lines.append(f"        {prop}")
        lines.append("      }")
    relationship_styles = [
        ("async", ["style dashed"]),
        ("cross_boundary", [
            f'color "{palette["cross_boundary"]["stroke"]}"',
            f'thickness {max(1, int(round(float(palette["cross_boundary"]["width"]))))}',
        ]),
        ("deprecated", [
            f'color "{palette["deprecated"]["stroke"]}"',
            "style dashed",
        ]),
    ]
    for tag, properties in relationship_styles:
        lines.append(f'      relationship "{tag}" {{')
        for prop in properties:
            lines.append(f"        {prop}")
        lines.append("      }")
    lines.extend([
        "    }",
        "  }",
        "}",
    ])
    return "\n".join(lines) + "\n"


# ------------------------------------------------------ adapter markdown page


def md_cell(value: Any) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def md_node_kind(entity: Dict[str, Any]) -> str:
    return {"SYS": "System", "CNT": "Container", "CMP": "Component",
            "EXT": "External", "PER": "Person"}.get(entity.get("kind", ""), "?")


def md_node_type(entity: Dict[str, Any]) -> str:
    kind = entity.get("kind")
    if kind == "SYS":
        return "—"
    if kind in ("EXT", "PER"):
        return entity.get("type", "—")
    tech = entity.get("tech_stack") or []
    base = entity.get("type", "")
    return f"{base}; {', '.join(tech)}" if tech else base


def md_node_status(entity: Dict[str, Any]) -> str:
    if entity.get("kind") not in ("CNT", "CMP"):
        return "—"
    return entity.get("status", "active")


def md_node_ref(entity: Dict[str, Any]) -> str:
    name = entity.get("name", "")
    return f"[{entity['id']}] {name}" if name else f"[{entity['id']}]"


def markdown_review_sections(nodes: List[Dict[str, Any]],
                             edges: List[Dict[str, Any]],
                             sys_node: Dict[str, Any], level: int,
                             focus: Optional[str]) -> List[str]:
    names = {n["id"]: n.get("name", "") for n in nodes}
    counts = Counter(n["kind"] for n in nodes)
    kind_order = [("SYS", "system"), ("CNT", "container"), ("CMP", "component"),
                  ("EXT", "external"), ("PER", "person")]
    count_text = ", ".join(f"{counts[k]} {label}{'' if counts[k] == 1 else 's'}"
                           for k, label in kind_order if counts[k])
    boundary = [e for e in edges if e["cross_boundary"]]

    if level == 1:
        scope = (f"This system-context view treats **{sys_node.get('name', '')}** as a "
                 "black box. It shows the external systems and people that interact "
                 "with it, with internal flows rolled up to system-level relationships.")
    elif level == 2:
        scope = (f"This container view shows the deployable/runtime units inside "
                 f"**{sys_node.get('name', '')}**, plus the external systems and people "
                 "they connect to. Component-level detail is intentionally hidden.")
    else:
        focus_name = names.get(focus, focus or "")
        scope = (f"This component view focuses on **{focus_name}**. It shows the "
                 "container's components, collapsed sibling containers, and direct "
                 "external/person dependencies.")

    lines = [
        "## Overview",
        "",
        scope,
        "",
        f"- **System:** "
        + (md_node_ref(sys_node) if level < 3 else md_cell(sys_node.get('name', ''))),
        f"- **View:** L{level} — "
        + {1: "System Context", 2: "Container View", 3: "Component View"}[level],
        f"- **Nodes:** {len(nodes)}" + (f" — {count_text}" if count_text else ""),
        f"- **Relationships:** {len(edges)}; **boundary crossings:** {len(boundary)}",
        "",
        "## Diagram",
        "",
    ]
    return lines


def markdown_view_label(level: int) -> str:
    return {1: "System Context", 2: "Container View",
            3: "Component View"}[level]


VISUAL_CLASS_LABELS = {
    "sysBoundary": ("System boundary", "system_boundary"),
    "container": ("Container", "container"),
    "datastore": ("Datastore", "datastore"),
    "queue": ("Queue", "queue"),
    "cache": ("Cache", "cache"),
    "component": ("Component", "component"),
    "external": ("External system", "external"),
    "personInternal": ("Person (internal)", "person_internal"),
    "personExternal": ("Person (external)", "person_external"),
    "deprecated": ("Deprecated element", "deprecated"),
}

PERSON_TYPE_LABELS = {"internal_person": "internal",
                      "external_person": "external"}


def markdown_legend_section(nodes: List[Dict[str, Any]],
                            edges: List[Dict[str, Any]], level: int,
                            theme: Dict[str, Any]) -> List[str]:
    """Class legend (050 item 7): one theme-styled chip per visual class
    present in the view, plus edge semantics when applicable."""
    palette = theme["palette"]
    present: List[str] = []
    for node in nodes:
        cls = visual_class(node)
        if cls not in present:
            present.append(cls)
    if level in (2, 3) and "sysBoundary" not in present:
        # The boundary cluster is styled even when the boundary entity is
        # not a listed node (L2 system, L3 focus container).
        present.insert(0, "sysBoundary")
    lines = ["## Legend", ""]
    for cls in present:
        label, key = VISUAL_CLASS_LABELS[cls]
        style = palette[key]
        lines.append(
            f'<span class="d4-chip" style="background:{style["fill"]}; '
            f'border:1.5px solid {style["stroke"]}; color:{style["text"]}">'
            f"{label}</span>")
    if any(edge["cross_boundary"] for edge in edges):
        cross = palette["cross_boundary"]
        lines.append(
            f'<span class="d4-chip" style="border:1.5px solid '
            f'{cross["stroke"]}; color:{cross["text"]}">🔒 '
            "Cross-boundary</span> — requires security review.")
    if any(not edge["sync"] for edge in edges):
        lines.append("Dashed connectors are asynchronous (open arrowhead).")
    lines.append("")
    return lines


def markdown_node_sections(nodes: List[Dict[str, Any]],
                           edges: List[Dict[str, Any]],
                           rels_by_id: Optional[Dict[str, Dict[str, Any]]]
                           = None) -> List[str]:
    names = {n["id"]: n.get("name", "") for n in nodes}
    rels_by_id = rels_by_id or {}
    show_status = any(md_node_status(n) != "—" and n.get("status", "active")
                      != "active" for n in nodes)
    show_standards = any(n.get("standards") for n in nodes)
    show_technology = any(n.get("tech_stack") for n in nodes)

    def kind_cell(node: Dict[str, Any]) -> str:
        kind = md_node_kind(node)
        raw_type = node.get("type", "")
        if node.get("kind") == "PER":
            type_label = PERSON_TYPE_LABELS.get(raw_type, raw_type)
        else:
            type_label = EXTERNAL_TYPE_LABEL.get(raw_type, raw_type)
        return f"{kind} · {type_label}" if type_label else kind

    lines = [
        "## Nodes",
        "",
        '<div class="d4-table-wrap">',
        '<table class="d4-table">',
        "  <thead>",
        "    <tr><th>ID</th><th>Name</th><th>Kind</th>"
        + ("<th>Technology</th>" if show_technology else "")
        + ("<th>Status</th>" if show_status else "")
        + ("<th>Standards</th>" if show_standards else "")
        + "</tr>",
        "  </thead>",
        "  <tbody>",
    ]
    for node in nodes:
        tech = node.get("tech_stack") or []
        technology = ", ".join(tech) if tech else ""
        cells = [
            f'      <td class="d4-id"><code>[{esc(node["id"])}]</code></td>',
            f"      <td>{esc(node.get('name', ''))}</td>",
            f"      <td>{esc(kind_cell(node))}</td>",
        ]
        if show_technology:
            cells.append(f"      <td>{esc(technology)}</td>")
        if show_status:
            cells.append(
                f'      <td class="d4-status">{esc(md_node_status(node))}'
                "</td>")
        if show_standards:
            standards = ", ".join(node.get("standards") or [])
            cells.append(f'      <td class="d4-std">{esc(standards)}</td>')
        lines.append("    <tr>\n" + "\n".join(cells) + "\n    </tr>")
    lines.extend(["  </tbody>", "</table>", "</div>", ""])

    notes = [n for n in nodes if n.get("description") or n.get("owner")]
    if notes:
        lines.extend(["### Node notes", ""])
        for node in notes:
            head = (f"- **{esc(node.get('name', ''))}** "
                    f"`[{node['id']}]`")
            if node.get("owner"):
                head += f" · owner: {esc(node['owner'])}"
            if node.get("description"):
                head += f" — {esc(node['description'])}"
            lines.append(head)

    # One row per relationship (v2.8, completed v2.10): each row uses the
    # relationship's own label, protocol, sync mode and status — not the
    # aggregated edge values — and columns constant across the view are
    # omitted.
    rows: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = []
    for edge in edges:
        for rel_id in edge["rel_ids"]:
            rel = rels_by_id.get(rel_id, {})
            rows.append((rel_id, edge, rel))
    show_sync = len({bool(r.get("sync", True))
                     for _, _, r in rows}) > 1
    show_rel_status = len({r.get("status", "active")
                           for _, _, r in rows}) > 1
    lines.extend([
        "",
        "## Relationships",
        "",
        '<div class="d4-table-wrap">',
        '<table class="d4-table">',
        "  <thead>",
        "    <tr><th>Relationship</th><th>From</th><th>To</th>"
        "<th>Action</th><th>Protocol</th>"
        + ("<th>Sync</th>" if show_sync else "")
        + ("<th>Status</th>" if show_rel_status else "")
        + "</tr>",
        "  </thead>",
        "  <tbody>",
    ])

    def endpoint(name: str, node_id: str) -> str:
        display = names.get(node_id, "") or node_id
        return (f"{esc(display)}<br>"
                f'<span class="d4-muted"><code>[{esc(node_id)}]</code>'
                "</span>")

    for rel_id, edge, rel in rows:
        action = rel.get("label") or "; ".join(edge["labels"])
        protocol = rel.get("protocol") or "—"
        cells = [
            f'      <td class="d4-id"><code>[{esc(rel_id)}]</code></td>',
            f"      <td>{endpoint('', edge['source'])}</td>",
            f"      <td>{endpoint('', edge['target'])}</td>",
            f"      <td>{esc(action)}</td>",
            f"      <td>{esc(protocol)}</td>",
        ]
        if show_sync:
            cells.append(
                f"      <td>{'sync' if rel.get('sync', True) else 'async'}"
                "</td>")
        if show_rel_status:
            cells.append(
                f'      <td class="d4-status">'
                f"{esc(rel.get('status', 'active'))}</td>")
        lines.append("    <tr>\n" + "\n".join(cells) + "\n    </tr>")
    lines.extend(["  </tbody>", "</table>", "</div>", ""])

    crossings = [e for e in edges if e["cross_boundary"]]
    if crossings:
        lines.extend(["## Boundary crossings", "",
                      "These relationships cross the system boundary and require "
                      "security review.", ""])
        for edge in crossings:
            for rel_id in edge["rel_ids"]:
                rel = rels_by_id.get(rel_id, {})
                action = rel.get("label") or "; ".join(edge["labels"])
                lines.append(
                    f"- **`[{esc(rel_id)}]`** {esc(edge['source'])} → "
                    f"{esc(edge['target'])} — {esc(action)}"
                )
    return lines


def render_markdown(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                    model: Dict[str, Any], level: int, focus: Optional[str],
                    arch_path: str, out_path: str,
                    theme: Optional[Dict[str, Any]] = None,
                    docs_dir: str = DEFAULT_DOCS_DIR,
                    project_root: Optional[str] = None,
                    view_name: Optional[str] = None) -> str:
    theme = theme or DEFAULT_THEME
    sys_node = model["system"]
    header = provenance_header(model, "markdown", level, focus, theme=theme)
    mermaid = render_mermaid(nodes, edges, model, level, focus, theme=theme)
    mermaid_body = mermaid.split("\n", 1)[1] if "\n" in mermaid else mermaid

    # Links are computed from the declared markdown output path so the artifact
    # remains byte-identical even when compiled to a temporary location.
    declared_md = next(
        (t for t in model["system"].get("render_targets", []) or []
         if t.get("format") == "markdown"
         and t.get("zoom_level") == level
         and (t.get("focus") == focus if level == 3 else not t.get("focus"))),
        None,
    )
    if declared_md and declared_md.get("output"):
        declared_out = resolve_output_path(
            arch_path, declared_md["output"], docs_dir, project_root
        )
        out_dir = os.path.dirname(os.path.abspath(declared_out))
    else:
        out_dir = os.path.dirname(os.path.abspath(out_path))
    sidecar_link = os.path.relpath(os.path.abspath(arch_path), start=out_dir)
    raw_target = next(
        (t for t in model["system"].get("render_targets", []) or []
         if t.get("format") == "mermaid"
         and t.get("zoom_level") == level
         and (t.get("focus") == focus if level == 3 else not t.get("focus"))),
        None,
    )
    raw_link = ""
    if raw_target and raw_target.get("output"):
        raw_abs = resolve_output_path(
            arch_path, raw_target["output"], docs_dir, project_root
        )
        raw_link = os.path.relpath(raw_abs, start=out_dir)

    view_label = markdown_view_label(level)
    title_id = sys_node["id"] if level < 3 else focus
    title_name = sys_node.get("name", "")
    if level == 3:
        focus_node = next((n for n in nodes if n["id"] == focus), None)
        if focus_node:
            title_name = focus_node.get("name", "")
    # 050 item 1: `Name — View` with the ID as a metadata chip; filtered
    # views append the view name so two pages never share an H1.
    title = f"{title_name} — L{level} {view_label}"
    if view_name and view_name != view_label:
        title += f" — {view_name}"
    metadata = f"**View:** L{level} {view_label}"
    if view_name and view_name != view_label:
        metadata += f" · **Named view:** {view_name}"
    if focus:
        metadata += f" · **Focus:** `{focus}`"
    metadata += f" · **Traceability:** `{title_id}`"
    lines = [
        f"<!-- {header} -->",
        f"# {title}",
        "",
        metadata,
        "",
        f"**Sidecar:** [`{os.path.basename(arch_path)}`]({sidecar_link})"
        + (f" · **Mermaid source:** [`{os.path.basename(raw_link)}`]({raw_link})"
           if raw_link else ""),
        "",
        "> Generated by D4. Do not edit this page; edit the sidecar and recompile.",
        "",
    ]
    lines.extend(markdown_review_sections(nodes, edges, sys_node, level, focus))
    lines.extend([
        "```mermaid",
        mermaid_body.rstrip("\n"),
        "```",
        "",
    ])
    lines.extend(markdown_legend_section(nodes, edges, level, theme))
    rels_by_id = {
        rel.get("id"): rel
        for rel in (model.get("system", {}).get("relationships", []) or [])
    }
    lines.extend(markdown_node_sections(nodes, edges, rels_by_id))
    return "\n".join(lines) + "\n"


# ------------------------------------------------ adapter architecture index


def render_architecture_index(model: Dict[str, Any], arch_path: str,
                              out_path: str,
                              theme: Optional[Dict[str, Any]] = None,
                              docs_dir: str = DEFAULT_DOCS_DIR,
                              project_root: Optional[str] = None) -> str:
    theme = theme or DEFAULT_THEME
    sys_node = model["system"]
    header = provenance_header(model, "architecture-index", 1, None, theme=theme)

    declared_index = next(
        (t for t in sys_node.get("render_targets", []) or []
         if t.get("format") == "architecture-index" and t.get("zoom_level") == 1),
        None,
    )
    if declared_index and declared_index.get("output"):
        declared_out = resolve_output_path(
            arch_path, declared_index["output"], docs_dir, project_root
        )
        out_dir = os.path.dirname(os.path.abspath(declared_out))
    else:
        out_dir = os.path.dirname(os.path.abspath(out_path))

    sidecar_link = os.path.relpath(os.path.abspath(arch_path), start=out_dir)
    l1_nodes, l1_edges = render_view(model, 1, None)
    mermaid = render_mermaid(l1_nodes, l1_edges, model, 1, None, theme=theme)
    mermaid_body = mermaid.split("\n", 1)[1] if "\n" in mermaid else mermaid

    by_level: Dict[int, List[str]] = {1: [], 2: [], 3: []}
    view_names = {1: "System Context", 2: "Container View", 3: "Component View"}
    for target in sys_node.get("render_targets", []) or []:
        if target.get("format") == "architecture-index":
            continue
        level = target.get("zoom_level")
        output = target.get("output")
        if level not in by_level or not output:
            continue
        target_abs = resolve_output_path(
            arch_path, output, docs_dir, project_root
        )
        link = os.path.relpath(target_abs, start=out_dir)
        by_level[level].append(
            f"- [{view_names[level]} — {target.get('format')}]({link})"
        )

    lines = [
        f"<!-- {header} -->",
        f"# [{sys_node['id']}] {sys_node.get('name', '')} — Architecture",
        "",
        f"**Sidecar:** [`{os.path.basename(arch_path)}`]({sidecar_link})",
        "",
        "> Generated by D4. Do not edit this page; edit the sidecar and recompile.",
        "",
        "## System Context",
        "",
        "```mermaid",
        mermaid_body.rstrip("\n"),
        "```",
        "",
        "## Detailed views",
        "",
    ]
    for level in (1, 2, 3):
        if by_level[level]:
            lines.append(f"### L{level} — {view_names[level]}")
            lines.extend(sorted(by_level[level]))
            lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- tickets


def render_tickets(model: Dict[str, Any]) -> str:
    lines: List[str] = ["# D4 Work Breakdown", ""]
    for item in ticket_items(model):
        lines.append(f"## {item['ticket_id']} — {item['title']}")
        lines.append(f"**Ticket ID:** `{item['ticket_id']}`")
        lines.append(f"**Type:** {item['type']}")
        lines.append(f"**Status:** {item['status']}")
        lines.append(f"**Traceability:** `{item['id']}`")
        if item["description"]:
            lines.append(f"**Description:** {item['description']}")
        if item["standards"]:
            lines.append(f"**Standards:** {', '.join(item['standards'])}")
        if item["kind"] == "REL":
            lines.append(f"**Required annotation:** `{item['annotation']}`")
            lines.append(f"**Required test name:** `{item['test_name']}`")
        else:
            lines.append(f"**Required annotation:** `{item['annotation']}`")
        lines.append("**Acceptance criteria:**")
        lines.append("- [ ] Implement the behaviour described above.")
        lines.append(f"- [ ] Add `{item['annotation']}` to the implementation.")
        if item["kind"] == "REL":
            lines.append(f"- [ ] Add a contract/integration test named `{item['test_name']}`.")
        else:
            lines.append("- [ ] Add a test referencing the ID.")
        lines.append(f"- [ ] Replace `{item['ticket_id']}` with the tracker ticket ID in `plan_refs` when filed.")
        lines.append("")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------- CLI


def write_out(path: str, content: str) -> None:
    if path == "-":
        sys.stdout.write(content)
        return
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)


def run_system_map(args) -> int:
    try:
        registry = load_registry(args.registry)
    except RegistryError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    models: Dict[str, Any] = {}
    for entry in registry.systems.values():
        try:
            model, _warnings = load_and_validate(str(entry.sidecar), None)
        except ModelError as exc:
            print(f"error: {exc.diag.message}", file=sys.stderr)
            return 2
        actual = model.get("system", {}).get("id")
        if actual != entry.system_id:
            print(
                f"error: registry entry {entry.system_id!r} points at "
                f"{entry.sidecar}, which declares {actual!r}",
                file=sys.stderr,
            )
            return 2
        models[entry.system_id] = model
    try:
        theme = load_resolved_theme(None, args.theme)
    except ThemeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    map_data = build_system_map(registry, models)
    content = render_system_map_mermaid(registry, map_data, theme)
    try:
        write_out(args.out, content)
    except OSError as exc:
        print(f"error: I/O error: {exc}", file=sys.stderr)
        return 4
    if args.json:
        print(json.dumps({
            "status": "ok",
            "systems": len(map_data["systems"]),
            "edges": len(map_data["edges"]),
            "out": args.out,
        }))
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="d4_compile.py",
                                     description=f"D4 deterministic compiler v{VERSION}")
    parser.add_argument("--version", action="version", version=GENERATOR)
    sub = parser.add_subparsers(dest="command")

    p_render = sub.add_parser("render", help="render a diagram")
    p_render.add_argument("--arch", required=True)
    p_render.add_argument("--target", required=True,
                          help="mermaid | drawio | plantuml")
    p_render.add_argument("--level", required=True, type=int, help="1 | 2 | 3")
    p_render.add_argument("--focus", default=None, help="CNT-ID, required for level 3")
    p_render.add_argument("--out", required=True)
    p_render.add_argument("--schema", default=None)
    p_render.add_argument("--config", default=None,
                          help="path to d4.config.yaml (default: next to sidecar)")
    p_render.add_argument("--no-config", action="store_true",
                          help="ignore an auto-discovered d4.config.yaml")
    p_render.add_argument("--theme", default=None,
                          help="path to a d4.theme.yaml; overrides the config theme")
    p_render.add_argument("--view", default=None,
                          help="named view ID from d4.views.yaml")
    p_render.add_argument("--views", default=None,
                          help="path to d4.views.yaml (default: next to sidecar)")
    p_render.add_argument("--json", action="store_true")

    p_tickets = sub.add_parser("tickets", help="generate work breakdown")
    p_tickets.add_argument("--arch", required=True)
    p_tickets.add_argument("--out", required=True)
    p_tickets.add_argument("--schema", default=None)
    p_tickets.add_argument("--json", action="store_true")

    p_system = sub.add_parser("system-map", help="render a registry-level system map")
    p_system.add_argument("--registry", required=True)
    p_system.add_argument("--target", default="mermaid",
                          choices=["mermaid"])
    p_system.add_argument("--out", required=True)
    p_system.add_argument("--theme", default=None,
                          help="path to a d4.theme.yaml")
    p_system.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help(sys.stderr)
        return 2
    if args.command == "system-map":
        return run_system_map(args)

    theme = None
    theme_warnings: List[str] = []
    docs_dir = DEFAULT_DOCS_DIR
    project_root = os.path.dirname(os.path.abspath(args.arch)) if args.command == "render" else None
    if args.command == "render":
        if args.config and args.no_config:
            print("error: --config and --no-config are mutually exclusive",
                  file=sys.stderr)
            return 2
        try:
            config_path = args.config
            if config_path is None and not args.no_config:
                config_path = discover_config([args.arch])
            config = load_config(config_path) if config_path else None
            theme = load_resolved_theme(
                config.theme if config else None, args.theme
            )
            theme_warnings = theme_support_warnings(theme, args.target)
            if config is not None:
                docs_dir = config.docs_dir
                project_root = os.path.dirname(config.path)
        except (ConfigError, ThemeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    try:
        model, _warnings = load_and_validate(args.arch, args.schema)
    except ModelError as exc:
        diag = exc.diag
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 2

    if args.command == "tickets":
        try:
            write_out(args.out, render_tickets(model))
        except OSError as exc:
            diag = Diag(DIAG_CODES["io"], "error", f"I/O error: {exc}")
            msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
                if args.json else f"[{diag.code}] {diag.message}"
            print(msg, file=sys.stderr)
            return 4
        if args.json:
            print(json.dumps({"status": "ok", "tickets": len(ticket_items(model)),
                              "out": args.out}))
        return 0

    # render mode
    if args.target not in SUPPORTED_TARGETS:
        diag = Diag(DIAG_CODES["target"], "error",
                    f"unsupported target {args.target!r}; supported: "
                    + ", ".join(SUPPORTED_TARGETS))
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 3
    if args.level not in (1, 2, 3):
        diag = Diag(DIAG_CODES["focus"], "error", f"invalid level {args.level}")
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 3
    if args.level == 3 and not args.focus:
        diag = Diag(DIAG_CODES["focus"], "error", "--focus is required for --level 3")
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 3
    if args.target == "architecture-index" and args.level != 1:
        diag = Diag(DIAG_CODES["target"], "error",
                    "architecture-index requires level 1")
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 3
    if args.level in (1, 2) and args.focus:
        diag = Diag(DIAG_CODES["focus"], "error", "--focus is forbidden for levels 1 and 2")
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 3

    view = None
    if args.view:
        try:
            views_path = args.views
            if views_path is None:
                views_path = discover_views([args.arch])
            if not views_path:
                print("error: --view requires --views or d4.views.yaml next to "
                      "the sidecar", file=sys.stderr)
                return 2
            views = load_views(views_path)
            view = views.views.get(args.view)
            if view is None:
                print(f"error: view {args.view!r} not found in {views_path}",
                      file=sys.stderr)
                return 2
            if os.path.abspath(str(view.sidecar)) != os.path.abspath(args.arch):
                print("error: view sidecar does not match --arch",
                      file=sys.stderr)
                return 2
            if (view.level != args.level or view.format != args.target
                    or (view.focus or None) != (args.focus or None)):
                print("error: view level/format/focus do not match the render "
                      "arguments", file=sys.stderr)
                return 2
            model = filter_model(model, view)
        except ViewError as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2

    try:
        nodes, edges = render_view(model, args.level, args.focus)
    except ModelError as exc:
        diag = exc.diag
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 2

    render_warnings: List[str] = []
    if args.target == "mermaid":
        content = render_mermaid(nodes, edges, model, args.level, args.focus,
                                 theme=theme)
    elif args.target == "drawio":
        content = render_drawio(nodes, edges, model, args.level, args.focus,
                                theme=theme, warnings=render_warnings)
    elif args.target == "plantuml":
        content = render_plantuml(nodes, edges, model, args.level, args.focus,
                                  theme=theme)
    elif args.target == "structurizr":
        content = render_structurizr(nodes, edges, model, args.level, args.focus,
                                     theme=theme)
    elif args.target == "markdown":
        content = render_markdown(
            nodes, edges, model, args.level, args.focus,
            args.arch, args.out, theme=theme, docs_dir=docs_dir,
            project_root=project_root,
            view_name=(view.name if view is not None else None),
        )
    else:
        content = render_architecture_index(
            model, args.arch, args.out, theme=theme, docs_dir=docs_dir,
            project_root=project_root,
        )

    try:
        write_out(args.out, content)
    except OSError as exc:
        diag = Diag(DIAG_CODES["io"], "error", f"I/O error: {exc}")
        msg = json.dumps({"status": "error", "diagnostics": [diag.to_dict()]}) \
            if args.json else f"[{diag.code}] {diag.message}"
        print(msg, file=sys.stderr)
        return 4

    if args.json:
        print(json.dumps({
            "status": "ok",
            "target": args.target,
            "level": args.level,
            "focus": args.focus,
            "nodes": len(nodes),
            "edges": len(edges),
            "model_sha256": model_sha256(model, args.target, args.level, args.focus),
            "theme": theme["name"] if theme else "default",
            "view": view.id if view else None,
            "warnings": theme_warnings + render_warnings,
            "out": args.out,
        }))
    else:
        for warning in theme_warnings + render_warnings:
            print(f"warning: {warning}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
