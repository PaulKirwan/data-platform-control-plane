"""Draw.io geometry inspection for readability diagnostics (v1.3)."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from d4_model import (  # noqa: E402
    estimate_label_height,
    label_char_width,
)

Point = Tuple[float, float]

TAG_RE = re.compile(r"<[^>]+>")
BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    width: float
    height: float

    @property
    def right(self) -> float:
        return self.x + self.width

    @property
    def bottom(self) -> float:
        return self.y + self.height

    @property
    def cx(self) -> float:
        return self.x + self.width / 2

    @property
    def cy(self) -> float:
        return self.y + self.height / 2


@dataclass(frozen=True)
class Vertex:
    id: str
    box: Box
    value: str
    parent: Optional[str]
    is_container: bool


@dataclass(frozen=True)
class EdgeGeometry:
    id: str
    source: str
    target: str
    points: Tuple[Point, ...]
    value: str
    label: str = ""
    label_position: float = 0.5
    label_offset: Point = (0.0, 0.0)


def _style_map(style: str) -> Dict[str, str]:
    result: Dict[str, str] = {}
    for part in style.split(";"):
        if "=" in part:
            key, value = part.split("=", 1)
            result[key.strip()] = value.strip()
    return result


def _geometry(element: ET.Element) -> Tuple[float, float, float, float]:
    geometry = element.find("mxGeometry")
    if geometry is None:
        return 0.0, 0.0, 0.0, 0.0
    return (
        round(float(geometry.get("x", 0) or 0), 1),
        round(float(geometry.get("y", 0) or 0), 1),
        round(float(geometry.get("width", 0) or 0), 1),
        round(float(geometry.get("height", 0) or 0), 1),
    )


def _plain_text(value: str) -> List[str]:
    value = BR_RE.sub("\n", value or "")
    value = TAG_RE.sub("", value)
    value = (value.replace("&amp;", "&").replace("&lt;", "<")
             .replace("&gt;", ">").replace("&quot;", '"'))
    return [line.strip() for line in value.split("\n") if line.strip()]


def parse_drawio(path: str | Path) -> Tuple[Dict[str, Vertex],
                                           List[EdgeGeometry]]:
    tree = ET.parse(path)
    cells = {element.get("id"): element for element in tree.iter("mxCell")
             if element.get("id") is not None}
    parents = {
        element.get("parent") for element in tree.iter("mxCell")
        if element.get("parent") not in (None, "0", "1")
    }

    vertices: Dict[str, Vertex] = {}
    for cell_id, element in cells.items():
        if element.get("vertex") != "1":
            continue
        style = element.get("style", "")
        parent = element.get("parent")
        if "edgeLabel" in style or (
                parent in cells and cells[parent].get("edge") == "1"):
            continue
        x, y, width, height = _geometry(element)
        origin_x = origin_y = 0.0
        seen = set()
        current = parent
        while current not in (None, "0", "1") and current in cells \
                and current not in seen:
            seen.add(current)
            parent_element = cells[current]
            if parent_element.get("vertex") == "1":
                px, py, _, _ = _geometry(parent_element)
                origin_x += px
                origin_y += py
            current = parent_element.get("parent")
        vertices[cell_id] = Vertex(
            id=cell_id,
            box=Box(origin_x + x, origin_y + y, width, height),
            value=element.get("value", ""),
            parent=parent,
            is_container=cell_id in parents,
        )

    edges: List[EdgeGeometry] = []
    for cell_id, element in cells.items():
        if element.get("edge") != "1":
            continue
        style = _style_map(element.get("style", ""))
        source = element.get("source", "")
        target = element.get("target", "")
        points: List[Point] = []

        def port(vertex_id: str, prefix: str) -> Optional[Point]:
            vertex = vertices.get(vertex_id)
            if vertex is None:
                return None
            x_attr = style.get(f"{prefix}X")
            y_attr = style.get(f"{prefix}Y")
            if x_attr is None or y_attr is None:
                return None
            return (
                round(vertex.box.x + float(x_attr) * vertex.box.width, 1),
                round(vertex.box.y + float(y_attr) * vertex.box.height, 1),
            )

        source_port = port(source, "exit")
        target_port = port(target, "entry")
        geometry = element.find("mxGeometry")
        if geometry is not None:
            for array in geometry.findall("Array"):
                if array.get("as") != "points":
                    continue
                for point in array.findall("mxPoint"):
                    points.append((round(float(point.get("x", 0) or 0), 1),
                                   round(float(point.get("y", 0) or 0), 1)))
        if source_port is not None:
            points.insert(0, source_port)
        if target_port is not None:
            points.append(target_port)
        edges.append(EdgeGeometry(
            id=cell_id, source=source, target=target,
            points=tuple(points), value=element.get("value", ""),
        ))

    labels: Dict[str, Tuple[str, float, Point]] = {}
    for cell_id, element in cells.items():
        parent = element.get("parent")
        if parent is None or element.get("vertex") != "1":
            continue
        if element.get("value") is None:
            continue
        geometry = element.find("mxGeometry")
        position = 0.0
        offset_x = offset_y = 0.0
        if geometry is not None:
            position = float(geometry.get("x", 0.0) or 0.0)
            for point in geometry.findall("mxPoint"):
                if point.get("as") == "offset":
                    offset_x = round(float(point.get("x", 0) or 0), 1)
                    offset_y = round(float(point.get("y", 0) or 0), 1)
        # mxGraph edge labels use x in [-1, 1], where 0 is the path midpoint.
        position = max(0.0, min(1.0, (position + 1) / 2))
        labels[parent] = (element.get("value", ""), position,
                          (offset_x, offset_y))

    if labels:
        edges = [
            EdgeGeometry(
                id=edge.id, source=edge.source, target=edge.target,
                points=edge.points, value=edge.value,
                label=labels.get(edge.id, ("", 0.5, (0.0, 0.0)))[0],
                label_position=labels.get(edge.id, ("", 0.5, (0.0, 0.0)))[1],
                label_offset=labels.get(edge.id, ("", 0.5, (0.0, 0.0)))[2],
            )
            for edge in edges
        ]
    return vertices, edges


def _segment_hits_box(start: Point, end: Point, box: Box) -> bool:
    if start[0] == end[0]:
        x = start[0]
        if box.x < x < box.right:
            low, high = sorted((start[1], end[1]))
            return low < box.bottom and high > box.y
    elif start[1] == end[1]:
        y = start[1]
        if box.y < y < box.bottom:
            low, high = sorted((start[0], end[0]))
            return low < box.right and high > box.x
    return False


def _crosses(a1: Point, a2: Point, b1: Point, b2: Point) -> bool:
    a_vertical = a1[0] == a2[0]
    b_vertical = b1[0] == b2[0]
    if a_vertical == b_vertical:
        return False
    if a_vertical:
        vertical, horizontal = (a1, a2), (b1, b2)
    else:
        vertical, horizontal = (b1, b2), (a1, a2)
    x = vertical[0][0]
    y = horizontal[0][1]
    low_y, high_y = sorted((vertical[0][1], vertical[1][1]))
    low_x, high_x = sorted((horizontal[0][0], horizontal[1][0]))
    return (low_x < x < high_x) and (low_y < y < high_y)


def _path_point(points: Sequence[Point], ratio: float) -> Point:
    if not points:
        return 0.0, 0.0
    if len(points) == 1:
        return points[0]
    lengths: List[float] = []
    total = 0.0
    for start, end in zip(points, points[1:]):
        length = abs(end[0] - start[0]) + abs(end[1] - start[1])
        lengths.append(length)
        total += length
    if total == 0:
        return points[0]
    target = total * max(0.0, min(1.0, ratio))
    walked = 0.0
    for (start, end), length in zip(zip(points, points[1:]), lengths):
        if walked + length >= target and length:
            part = (target - walked) / length
            return (start[0] + (end[0] - start[0]) * part,
                    start[1] + (end[1] - start[1]) * part)
        walked += length
    return points[-1]


def _path_midpoint(points: Sequence[Point]) -> Point:
    return _path_point(points, 0.5)


def canvas_size(path: str | Path) -> Tuple[float, float]:
    """Bounding size of every vertex, waypoint, and edge label in a
    Draw.io file (v2.7 includes edge-label boxes; v2.10 includes negative
    extents via min as well as max so it tracks the published bounds)."""
    vertices, edges = parse_drawio(path)
    min_x = min_y = float("inf")
    max_x = max_y = float("-inf")

    def extend(x: float, y: float) -> None:
        nonlocal min_x, min_y, max_x, max_y
        min_x = min(min_x, x)
        min_y = min(min_y, y)
        max_x = max(max_x, x)
        max_y = max(max_y, y)

    for vertex in vertices.values():
        extend(vertex.box.x, vertex.box.y)
        extend(vertex.box.right, vertex.box.bottom)
    for edge in edges:
        for x, y in edge.points:
            extend(x, y)
        # Edge labels can extend past the routed path; include their
        # estimated boxes so geometry-based bounds track published bounds.
        lines = _plain_text(edge.label or edge.value)
        if not lines:
            continue
        if len(edge.points) >= 2:
            midpoint = _path_point(edge.points, edge.label_position)
        else:
            source = vertices.get(edge.source)
            target = vertices.get(edge.target)
            if source is None or target is None:
                continue
            midpoint = ((source.box.cx + target.box.cx) / 2,
                        (source.box.cy + target.box.cy) / 2)
        width = max(len(line) for line in lines) * 6.5
        height = len(lines) * 16.0
        cx = midpoint[0] + edge.label_offset[0]
        cy = midpoint[1] + edge.label_offset[1]
        extend(cx - width / 2, cy - height / 2)
        extend(cx + width / 2, cy + height / 2)
    if min_x == float("inf"):
        return 0.0, 0.0
    return max_x - min_x, max_y - min_y


def _endpoint_text_band(vertex: Vertex, scale: float) -> Optional[Box]:
    """Estimated text area inside an endpoint node's box (v2.9.1).

    D4-L061 skips an edge's own endpoints for whole-box overlap because a
    label may touch the border next to its port; but a label covering the
    endpoint's text (the node's HTML label) hides the very node it points
    at. The band is horizontally inset 4 px and vertically centred, sized
    by the node's estimated label lines.
    """
    lines = _plain_text(vertex.value)
    if not lines:
        return None
    height = max(1.0, len(lines) * 16.0 * scale)
    height = min(height, max(1.0, vertex.box.height - 8.0))
    width = max(1.0, vertex.box.width - 8.0)
    return Box(vertex.box.x + 4.0,
               vertex.box.cy - height / 2.0,
               width, height)


_FONT_SIZE_RE = re.compile(r"font-size:\s*([0-9.]+)px")
_MONO_RE = re.compile(r"font-family\s*:\s*[^;\"']*monospace",
                      re.IGNORECASE)


def _value_lines_with_sizes(value: str,
                            default_size: float
                            ) -> List[Tuple[str, float, bool]]:
    """Plain label lines as ``(text, font_size_px, monospace)`` (v2.14).

    Anatomy-theme labels carry inline ``font-size:NNpx`` spans and ID lines
    also carry ``font-family:monospace``; lines without one use
    ``default_size`` (the theme body size) and the sans-serif face.
    """
    lines: List[Tuple[str, float, bool]] = []
    for raw in BR_RE.split(value or ""):
        match = _FONT_SIZE_RE.search(raw)
        size = float(match.group(1)) if match else default_size
        mono = bool(_MONO_RE.search(raw))
        for text in _plain_text(raw):
            lines.append((text, size, mono))
    return lines


def geometry_findings(path: str | Path,
                      max_label_chars: int = 36,
                      body_size: float = 12.0,
                      label_padding: float = 8.0
                      ) -> List[Tuple[str, str, str]]:
    """Return (code, severity, message) readability findings."""
    vertices, edges = parse_drawio(path)
    findings: List[Tuple[str, str, str]] = []

    # Character and line metrics scale with the theme body size (6.5 px and
    # 16 px are the 12 px defaults).
    scale = body_size / 12.0
    char_width = 6.5 * scale
    for vertex in vertices.values():
        if vertex.is_container:
            continue
        sized = _value_lines_with_sizes(vertex.value, body_size)
        if not sized:
            continue
        # v2.14: width check uses each line's rendered font size and face
        # (0.6 em monospace for anatomy ID lines, sans otherwise), the
        # theme's label padding, and reports the width the label needs.
        inner = 2.0 * max(0.0, float(label_padding))
        worst_width = 0.0
        widest = 0
        for text, size, monospace in sized:
            cw = label_char_width(size, monospace)
            words = text.split()
            word_max = max((len(word) for word in words), default=0)
            width = word_max * cw
            if width > worst_width:
                worst_width = width
                widest = word_max
        if worst_width > vertex.box.width - inner:
            needed_px = int(math.ceil(worst_width + inner))
            findings.append((
                "D4-L058", "warning",
                f"{vertex.id}: label is wider than its box "
                f"({widest} chars need ≥ {needed_px} px vs "
                f"{int(vertex.box.width)} px)",
            ))
        # v2.10/v2.13: vertical fit — the shared wrap estimate used by the
        # layout's auto_node_height (identical text, sizes, faces, padding).
        available = max(1.0, vertex.box.width - inner)
        wrapped, needed = estimate_label_height(sized, available)
        if needed > vertex.box.height:
            findings.append((
                "D4-L058", "warning",
                f"{vertex.id}: label wraps taller than its box "
                f"({wrapped} lines ≈ {needed:.0f} px vs "
                f"{int(vertex.box.height)} px box)",
            ))

    label_boxes: List[Tuple[str, Box]] = []
    for edge in edges:
        if len(edge.points) < 2:
            continue
        for start, end in zip(edge.points, edge.points[1:]):
            if abs(start[0] - end[0]) > 0.1 and abs(start[1] - end[1]) > 0.1:
                findings.append((
                    "D4-L059", "error",
                    f"{edge.id}: non-orthogonal segment "
                    f"({start[0]:.0f},{start[1]:.0f})->({end[0]:.0f},{end[1]:.0f})",
                ))
                break
            for vertex in vertices.values():
                if vertex.id in (edge.source, edge.target):
                    continue
                if vertex.is_container:
                    continue
                if _segment_hits_box(start, end, vertex.box):
                    findings.append((
                        "D4-L059", "error",
                        f"{edge.id}: route passes through {vertex.id}",
                    ))
                    break

        lines = _plain_text(edge.label or edge.value)
        if lines:
            midpoint = _path_point(edge.points, edge.label_position)
            midpoint = (midpoint[0] + edge.label_offset[0],
                        midpoint[1] + edge.label_offset[1])
            width = max(len(line) for line in lines) * char_width
            height = len(lines) * 16.0 * scale
            left = midpoint[0] - width / 2
            top = midpoint[1] - height / 2
            label_box = Box(left, top, width, height)
            label_boxes.append((edge.id, label_box))
            for vertex in vertices.values():
                if vertex.id in (edge.source, edge.target):
                    continue
                if vertex.is_container:
                    continue
                box = vertex.box
                if (label_box.x < box.right and box.x < label_box.right
                        and label_box.y < box.bottom
                        and box.y < label_box.bottom):
                    findings.append((
                        "D4-L061", "error",
                        f"{edge.id}: label overlaps {vertex.id}",
                    ))
                    break
            # v2.9.1: an edge label must not cover its own endpoint's text
            # band either (review 054 — previously invisible to the gate).
            for endpoint_id in (edge.source, edge.target):
                endpoint = vertices.get(endpoint_id)
                if endpoint is None or endpoint.is_container:
                    continue
                band = _endpoint_text_band(endpoint, scale)
                if band is None:
                    continue
                if (label_box.x < band.right and band.x < label_box.right
                        and label_box.y < band.bottom
                        and band.y < label_box.bottom):
                    findings.append((
                        "D4-L061", "error",
                        f"{edge.id}: label overlaps {endpoint_id} text",
                    ))
                    break

    for index, (first_id, first_box) in enumerate(label_boxes):
        for second_id, second_box in label_boxes[index + 1:]:
            if (first_box.x < second_box.right
                    and second_box.x < first_box.right
                    and first_box.y < second_box.bottom
                    and second_box.y < first_box.bottom):
                findings.append((
                    "D4-L061", "error",
                    f"{first_id} and {second_id}: labels overlap",
                ))

    crossings = 0
    for index, first in enumerate(edges):
        for second in edges[index + 1:]:
            for a1, a2 in zip(first.points, first.points[1:]):
                for b1, b2 in zip(second.points, second.points[1:]):
                    if _crosses(a1, a2, b1, b2):
                        crossings += 1
    if crossings > 40:
        findings.append((
            "D4-L059", "warning",
            f"view has {crossings} edge crossings; consider splitting the view",
        ))
    return findings
