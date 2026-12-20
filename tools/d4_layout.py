"""Deterministic layered layout for D4 diagram adapters (v1.3).

The layout is a compact Sugiyama-style pipeline:

1. classify nodes into inner (inside the focus/system boundary) and outer;
2. collapse strongly connected components and assign layers by longest path;
3. order each layer with deterministic barycenter sweeps;
4. wrap over-wide layers into extra rows;
5. assign integer coordinates and place outer nodes by connectivity;
6. route edges orthogonally through layer channels and side channels.

Every coordinate is an integer and every tie is broken by ID, so the same
model and theme always produce byte-identical geometry.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from d4_model import (  # noqa: E402
    estimate_label_height,
    label_padding,
    label_text_lines,
    node_parts,
)
from d4_readability import BUDGETS  # noqa: E402

Point = Tuple[int, int]

# Actor glyph geometry shared with the Draw.io renderer (contract §7.1).
# Person nodes rendered with the `actor` shape get a slot tall enough for the
# glyph plus the full four-part label (one 16 px line per label part), so the
# label never overflows the slot and edge ports/labels clear the text.
ACTOR_GLYPH_WIDTH = 40
ACTOR_GLYPH_HEIGHT = 80
ACTOR_LINE_HEIGHT = 16


def actor_uses_glyph(entity: Dict[str, Any],
                     theme: Optional[Dict[str, Any]]) -> bool:
    """True when the node renders as an `umlActor` glyph (default theme)."""
    if entity.get("kind") != "PER":
        return False
    shapes = (theme or {}).get("shapes", {})
    return shapes.get("person", "actor") == "actor"


def actor_label_band(entity: Dict[str, Any], body_size: float = 12.0) -> int:
    """Vertical space the node's label lines need below the glyph (v2.12:
    scales with the theme body size, so actor labels fit at 14 px too)."""
    lines = max(1, len(node_parts(entity)))
    return int(math.ceil(lines * ACTOR_LINE_HEIGHT * body_size / 12.0))


def node_heights(nodes: Sequence[Dict[str, Any]],
                 theme: Optional[Dict[str, Any]],
                 node_height: int,
                 node_width: int = 240) -> Dict[str, int]:
    """Per-node slot heights.

    Actor slots reserve the label band (body-size scaled). With the optional
    ``layout.auto_node_height`` token (v2.12), other nodes grow to fit their
    wrapped label lines (capped by ``layout.max_node_height`` when set) so a
    long tech stack does not force a project-wide height increase.
    """
    tokens = (theme or {}).get("layout", {})
    body_size = float(((theme or {}).get("typography") or {}).get(
        "body_size", 12) or 12)
    auto = bool(tokens.get("auto_node_height"))
    cap_raw = tokens.get("max_node_height")
    cap = int(cap_raw) if cap_raw is not None else None
    heights: Dict[str, int] = {}
    for node in nodes:
        height = node_height
        if actor_uses_glyph(node, theme):
            height = max(node_height,
                         ACTOR_GLYPH_HEIGHT + actor_label_band(node, body_size))
        elif auto:
            # v2.13: wrap the same rendered text with the same per-part
            # sizes as the linter's D4-L058 vertical check.
            lines = label_text_lines(node, theme)
            _, needed_height = estimate_label_height(
                lines, max(1.0, node_width - 2.0 * label_padding(theme)))
            needed = int(math.ceil(needed_height)) + 8
            height = max(node_height, needed)
            if cap is not None:
                height = min(height, max(node_height, cap))
        heights[node["id"]] = height
    return heights


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    width: int
    height: int

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def cx(self) -> int:
        return self.x + self.width // 2

    @property
    def cy(self) -> int:
        return self.y + self.height // 2


@dataclass(frozen=True)
class LayoutNode:
    id: str
    kind: str
    box: Box
    layer: int
    role: str  # "inner", "outer", or "boundary"


@dataclass(frozen=True)
class LayoutEdge:
    source: str
    target: str
    rel_ids: Tuple[str, ...]
    source_port: Point
    target_port: Point
    source_side: str
    target_side: str
    points: Tuple[Point, ...]


@dataclass(frozen=True)
class Layout:
    nodes: Dict[str, LayoutNode]
    edges: Tuple[LayoutEdge, ...]
    boundary: Optional[Box]
    width: int
    height: int
    margin: int

    def node_box(self, node_id: str) -> Optional[Box]:
        node = self.nodes.get(node_id)
        return node.box if node else None


# ------------------------------------------------------------------ layering


def _strongly_connected(ids: Sequence[str],
                        adjacency: Dict[str, Set[str]]) -> List[List[str]]:
    """Tarjan's algorithm with deterministic iteration order."""
    index_counter = [0]
    stack: List[str] = []
    on_stack: Set[str] = set()
    indices: Dict[str, int] = {}
    lowlink: Dict[str, int] = {}
    result: List[List[str]] = []

    def strongconnect(node: str) -> None:
        indices[node] = index_counter[0]
        lowlink[node] = index_counter[0]
        index_counter[0] += 1
        stack.append(node)
        on_stack.add(node)
        for neighbour in sorted(adjacency.get(node, ())):
            if neighbour not in indices:
                strongconnect(neighbour)
                lowlink[node] = min(lowlink[node], lowlink[neighbour])
            elif neighbour in on_stack:
                lowlink[node] = min(lowlink[node], indices[neighbour])
        if lowlink[node] == indices[node]:
            component: List[str] = []
            while True:
                member = stack.pop()
                on_stack.remove(member)
                component.append(member)
                if member == node:
                    break
            result.append(sorted(component))

    for node in sorted(ids):
        if node not in indices:
            strongconnect(node)
    return result


def _assign_layers(ids: Sequence[str],
                   edges: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    adjacency: Dict[str, Set[str]] = {node: set() for node in ids}
    known = set(ids)
    for edge in edges:
        src, tgt = edge["source"], edge["target"]
        if src in known and tgt in known and src != tgt:
            adjacency[src].add(tgt)

    components = _strongly_connected(ids, adjacency)
    component_of: Dict[str, int] = {}
    for index, component in enumerate(components):
        for node in component:
            component_of[node] = index

    component_edges: Dict[int, Set[int]] = defaultdict(set)
    incoming: Dict[int, int] = {index: 0 for index in range(len(components))}
    for src in sorted(adjacency):
        for tgt in sorted(adjacency[src]):
            a, b = component_of[src], component_of[tgt]
            if a != b and b not in component_edges[a]:
                component_edges[a].add(b)
                incoming[b] += 1

    ready = sorted(index for index, count in incoming.items() if count == 0)
    layers: Dict[int, int] = {index: 0 for index in ready}
    while ready:
        current = ready.pop(0)
        for target in sorted(component_edges[current]):
            layers[target] = max(layers.get(target, 0),
                                 layers[current] + 1)
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)
                ready.sort()

    return {node: layers[component_of[node]] for node in ids}


def _order_layers(layer_of: Dict[str, int],
                  edges: Sequence[Dict[str, Any]]) -> List[List[str]]:
    layers: Dict[int, List[str]] = defaultdict(list)
    for node, layer in layer_of.items():
        layers[layer].append(node)
    for layer in layers.values():
        layer.sort()
    max_layer = max(layers) if layers else 0
    ordered = [layers[index] for index in range(max_layer + 1)]

    neighbours: Dict[str, Set[str]] = defaultdict(set)
    for edge in edges:
        src, tgt = edge["source"], edge["target"]
        if src in layer_of and tgt in layer_of:
            neighbours[src].add(tgt)
            neighbours[tgt].add(src)

    def reorder(current: List[str], adjacent: List[str]) -> List[str]:
        position = {node: index for index, node in enumerate(adjacent)}
        keys: List[Tuple[float, str]] = []
        for index, node in enumerate(current):
            linked = [position[n] for n in neighbours[node] if n in position]
            barycenter = (sum(linked) / len(linked)) if linked else float(index)
            keys.append((barycenter, node))
        keys.sort()
        return [node for _, node in keys]

    for _ in range(4):
        for index in range(1, len(ordered)):
            ordered[index] = reorder(ordered[index], ordered[index - 1])
        for index in range(len(ordered) - 2, -1, -1):
            ordered[index] = reorder(ordered[index], ordered[index + 1])
    return ordered


def _wrap_layers(layers: List[List[str]], node_width: int, gap_x: int,
                 max_width: int) -> List[List[str]]:
    if not layers:
        return layers
    max_per_row = max(1, (max_width + gap_x) // (node_width + gap_x))
    wrapped: List[List[str]] = []
    for layer in layers:
        for start in range(0, len(layer), max_per_row):
            wrapped.append(layer[start:start + max_per_row])
    return wrapped


def _layer_width(layer: Sequence[str], node_width: int, gap_x: int) -> int:
    if not layer:
        return 0
    return len(layer) * node_width + (len(layer) - 1) * gap_x


def _place_layers(layers: List[List[str]], node_width: int, node_height: int,
                  gap_x: int, gap_y: int,
                  heights: Optional[Dict[str, int]] = None
                  ) -> Tuple[Dict[str, Box], int, int]:
    heights = heights or {}
    widths = [_layer_width(layer, node_width, gap_x) for layer in layers]
    max_width = max(widths) if widths else 0
    boxes: Dict[str, Box] = {}
    y = 0
    for layer, width in zip(layers, widths):
        layer_height = max((heights.get(node, node_height)
                            for node in layer), default=node_height)
        x = (max_width - width) // 2
        for node in layer:
            boxes[node] = Box(x, y, node_width, heights.get(node, node_height))
            x += node_width + gap_x
        y += layer_height + gap_y
    height = y - gap_y if layers else 0
    return boxes, max_width, height


# ------------------------------------------------------------------- routing


def _port(box: Box, side: str) -> Tuple[Point, str]:
    if side == "top":
        return (box.cx, box.y), "top"
    if side == "bottom":
        return (box.cx, box.bottom), "bottom"
    if side == "left":
        return (box.x, box.cy), "left"
    return (box.right, box.cy), "right"


def _clean_points(points: Iterable[Point], source: Point,
                  target: Point) -> Tuple[Point, ...]:
    cleaned: List[Point] = []
    for point in points:
        if point == source or point == target:
            continue
        if cleaned and cleaned[-1] == point:
            continue
        cleaned.append(point)
    # Drop a middle point that is collinear with its neighbours.
    result: List[Point] = []
    for point in cleaned:
        if len(result) >= 2:
            a, b = result[-1], result[-2]
            if (a[0] == b[0] == point[0]) or (a[1] == b[1] == point[1]):
                result.pop()
        result.append(point)
    return tuple(result)


def _row_gap(meta: Tuple[str, int, int, int, int], gap_y: int) -> int:
    """Channel between an outer node's row band and its neighbour row.

    The meta tuple is ``(side, column, row, row_y, row_height)`` where
    ``row_y``/``row_height`` are side-wide (aligned across columns). Row 0
    routes through the gap below its row; later rows route through the gap
    above.
    """
    _, _, row, row_y, row_height = meta
    if row > 0:
        return row_y - gap_y // 2
    return row_y + row_height + gap_y // 2


def _route_edge(
    edge: Dict[str, Any],
    infos: Dict[str, Tuple[Box, Optional[int], str]],
    outer_meta: Dict[str, Tuple[str, int, int, int, int]],
    column_x: Dict[Tuple[str, int], int],
    boundary: Optional[Box],
    channel_above: Sequence[int],
    channel_below: Sequence[int],
    left_channel: int,
    right_channel: int,
    gap_x: int,
    gap_y: int,
    padding: int,
    title_height: int,
) -> Optional[LayoutEdge]:
    src, tgt = edge["source"], edge["target"]
    if src not in infos or tgt not in infos:
        return None
    s_box, s_layer, s_role = infos[src]
    t_box, t_layer, t_role = infos[tgt]

    source_port: Point
    target_port: Point
    source_side: str
    target_side: str
    points: List[Point] = []

    if s_role == "inner" and t_role == "inner":
        assert s_layer is not None and t_layer is not None
        if s_layer == t_layer:
            use_above = s_layer == len(channel_below) - 1 and s_layer > 0
            side = "top" if use_above else "bottom"
            channel = (channel_above[s_layer] if use_above
                       else channel_below[s_layer])
            source_port, source_side = _port(s_box, side)
            target_port, target_side = _port(t_box, side)
            if source_port[0] != target_port[0]:
                points = [(source_port[0], channel),
                          (target_port[0], channel)]
        elif s_layer < t_layer:
            source_port, source_side = _port(s_box, "bottom")
            target_port, target_side = _port(t_box, "top")
            if t_layer == s_layer + 1:
                middle = (source_port[1] + target_port[1]) // 2
                if source_port[0] != target_port[0]:
                    points = [(source_port[0], middle),
                              (target_port[0], middle)]
            else:
                left_cost = (abs(source_port[0] - left_channel)
                             + abs(target_port[0] - left_channel))
                right_cost = (abs(source_port[0] - right_channel)
                              + abs(target_port[0] - right_channel))
                side_x = left_channel if left_cost <= right_cost else right_channel
                points = [
                    (source_port[0], channel_below[s_layer]),
                    (side_x, channel_below[s_layer]),
                    (side_x, channel_above[t_layer]),
                    (target_port[0], channel_above[t_layer]),
                ]
        else:
            source_port, source_side = _port(s_box, "top")
            target_port, target_side = _port(t_box, "bottom")
            if s_layer == t_layer + 1:
                middle = (source_port[1] + target_port[1]) // 2
                if source_port[0] != target_port[0]:
                    points = [(source_port[0], middle),
                              (target_port[0], middle)]
            else:
                left_cost = (abs(source_port[0] - left_channel)
                             + abs(target_port[0] - left_channel))
                right_cost = (abs(source_port[0] - right_channel)
                              + abs(target_port[0] - right_channel))
                side_x = left_channel if left_cost <= right_cost else right_channel
                points = [
                    (source_port[0], channel_above[s_layer]),
                    (side_x, channel_above[s_layer]),
                    (side_x, channel_below[t_layer]),
                    (target_port[0], channel_below[t_layer]),
                ]

    elif s_role == "inner" and t_role == "outer":
        assert s_layer is not None and boundary is not None
        side, _, row, _, _ = outer_meta[tgt]
        gap = _row_gap(outer_meta[tgt], gap_y)
        target_side = "top" if row > 0 else "bottom"
        source_port, source_side = _port(s_box, "bottom")
        target_port, target_side = _port(t_box, target_side)
        channel = channel_below[s_layer]
        boundary_x = boundary.x if side == "left" else boundary.right
        points = [
            (source_port[0], channel),
            (boundary_x, channel),
            (boundary_x, gap),
            (target_port[0], gap),
        ]

    elif s_role == "outer" and t_role == "inner":
        assert t_layer is not None and boundary is not None
        side, _, row, _, _ = outer_meta[src]
        gap = _row_gap(outer_meta[src], gap_y)
        source_side = "top" if row > 0 else "bottom"
        source_port, source_side = _port(s_box, source_side)
        target_port, target_side = _port(t_box, "bottom")
        channel = channel_below[t_layer]
        boundary_x = boundary.x if side == "left" else boundary.right
        points = [
            (source_port[0], gap),
            (boundary_x, gap),
            (boundary_x, channel),
            (target_port[0], channel),
        ]

    elif s_role == "boundary" and t_role == "inner":
        assert t_layer is not None and boundary is not None
        side = "left" if t_box.cx < boundary.cx else "right"
        channel = channel_above[t_layer]
        source_port = (boundary.x if side == "left" else boundary.right,
                       channel)
        source_side = side
        target_port, target_side = _port(t_box, "top")
        points = [(target_port[0], channel)]

    elif s_role == "inner" and t_role == "boundary":
        assert s_layer is not None and boundary is not None
        side = "left" if s_box.cx < boundary.cx else "right"
        channel = channel_above[s_layer]
        source_port, source_side = _port(s_box, "top")
        target_port = (boundary.x if side == "left" else boundary.right,
                       channel)
        target_side = side
        points = [(source_port[0], channel)]

    elif s_role == "boundary" and t_role == "outer":
        assert boundary is not None
        side, _, row, _, _ = outer_meta[tgt]
        gap = _row_gap(outer_meta[tgt], gap_y)
        target_side = "top" if row > 0 else "bottom"
        boundary_x = boundary.x if side == "left" else boundary.right
        port_y = max(boundary.y + title_height + 4,
                     min(boundary.bottom - padding, gap))
        source_port = (boundary_x, port_y)
        source_side = side
        target_port, target_side = _port(t_box, target_side)
        points = []
        if port_y != gap:
            points.append((boundary_x, gap))
        points.append((target_port[0], gap))

    elif s_role == "outer" and t_role == "boundary":
        assert boundary is not None
        side, _, row, _, _ = outer_meta[src]
        gap = _row_gap(outer_meta[src], gap_y)
        source_side = "top" if row > 0 else "bottom"
        source_port, source_side = _port(s_box, source_side)
        boundary_x = boundary.x if side == "left" else boundary.right
        port_y = max(boundary.y + title_height + 4,
                     min(boundary.bottom - padding, gap))
        target_port = (boundary_x, port_y)
        target_side = side
        points = [(source_port[0], gap)]
        if port_y != gap:
            points.append((boundary_x, gap))

    elif s_role == "outer" and t_role == "outer":
        s_side, s_col, s_row, _, _ = outer_meta[src]
        t_side, t_col, t_row, _, _ = outer_meta[tgt]
        if s_side == t_side and s_col == t_col:
            if t_box.cy >= s_box.cy:
                source_port, source_side = _port(s_box, "bottom")
                target_port, target_side = _port(t_box, "top")
            else:
                source_port, source_side = _port(s_box, "top")
                target_port, target_side = _port(t_box, "bottom")
        elif s_side == t_side:
            gap_s = _row_gap(outer_meta[src], gap_y)
            gap_t = _row_gap(outer_meta[tgt], gap_y)
            s_side_port = "top" if s_row > 0 else "bottom"
            t_side_port = "top" if t_row > 0 else "bottom"
            source_port, source_side = _port(s_box, s_side_port)
            target_port, target_side = _port(t_box, t_side_port)
            channel = (column_x[(s_side, s_col)]
                       + column_x[(t_side, t_col)] + s_box.width) // 2
            points = [
                (source_port[0], gap_s),
                (channel, gap_s),
                (channel, gap_t),
                (target_port[0], gap_t),
            ]
        else:
            assert boundary is not None
            top = boundary.y - gap_y // 2
            source_port, source_side = _port(s_box, "top")
            target_port, target_side = _port(t_box, "top")
            points = [(source_port[0], top), (target_port[0], top)]

    else:  # boundary -> boundary or an unexpected combination
        return None

    return LayoutEdge(
        source=src,
        target=tgt,
        rel_ids=tuple(edge.get("rel_ids", ())),
        source_port=source_port,
        target_port=target_port,
        source_side=source_side,
        target_side=target_side,
        points=_clean_points(points, source_port, target_port),
    )


# -------------------------------------------------------------------- public


def layout_diagram(nodes: Sequence[Dict[str, Any]],
                   edges: Sequence[Dict[str, Any]],
                   level: int,
                   focus: Optional[str],
                   theme: Optional[Dict[str, Any]] = None) -> Layout:
    """Lay out one rendered view. All coordinates are integers."""
    tokens = (theme or {}).get("layout", {})
    node_width = int(tokens.get("node_width", 240))
    node_height = int(tokens.get("node_height", 100))
    gap_x = int(tokens.get("gap_x", 40))
    gap_y = int(tokens.get("gap_y", 40))
    padding = int(tokens.get("boundary_padding", 40))
    outside_gap = int(tokens.get("outside_gap", 60))
    margin = 40
    title_height = 36
    min_boundary_width = 560
    min_boundary_height = 400
    max_layer_width = int(tokens.get("max_layer_width", 1600))
    outer_max_height = int(tokens.get("outer_max_height", 1200))
    outer_max_width = int(tokens.get("outer_max_width", 0))
    body_size = float(((theme or {}).get("typography") or {}).get(
        "body_size", 12) or 12)
    viewport_scale = body_size / 12.0

    by_id = {node["id"]: node for node in nodes}
    heights = node_heights(nodes, theme, node_height, node_width)
    sys_id = next((node["id"] for node in nodes if node["kind"] == "SYS"),
                  None)
    boundary_id: Optional[str]
    if level == 2:
        boundary_id = sys_id
    elif level == 3:
        boundary_id = focus
    else:
        boundary_id = None

    inner: List[str] = []
    outer: List[str] = []
    for node in nodes:
        node_id = node["id"]
        if node_id == boundary_id:
            continue
        if level == 1:
            inner.append(node_id)
        elif level == 2:
            (inner if node["kind"] == "CNT" else outer).append(node_id)
        else:
            (inner if node["kind"] == "CMP" else outer).append(node_id)

    inner_set = set(inner)
    inner_edges = [edge for edge in edges
                   if edge["source"] in inner_set
                   and edge["target"] in inner_set]
    layer_of = _assign_layers(inner, inner_edges)
    layers = _order_layers(layer_of, inner_edges)
    layers = _wrap_layers(layers, node_width, gap_x, max_layer_width)
    layer_of = {node: index for index, layer in enumerate(layers)
                for node in layer}

    boxes, inner_width, inner_height = _place_layers(
        layers, node_width, node_height, gap_x, gap_y, heights)

    boundary: Optional[Box] = None
    if boundary_id is not None:
        content_width = max(inner_width, min_boundary_width - 2 * padding)
        content_height = max(
            inner_height, min_boundary_height - 2 * padding - title_height)
        boundary = Box(
            margin, margin,
            content_width + 2 * padding,
            content_height + 2 * padding + title_height,
        )
        offset_x = (boundary.x + padding
                    + (content_width - inner_width) // 2)
        offset_y = (boundary.y + title_height + padding
                    + (content_height - inner_height) // 2)
        boxes = {
            node: Box(box.x + offset_x, box.y + offset_y,
                      box.width, box.height)
            for node, box in boxes.items()
        }
    else:
        boxes = {
            node: Box(box.x + margin, box.y + margin,
                      box.width, box.height)
            for node, box in boxes.items()
        }

    outer_boxes: Dict[str, Box] = {}
    outer_meta: Dict[str, Tuple[str, int, int, int, int]] = {}
    column_x: Dict[Tuple[str, int], int] = {}
    if outer and boundary is not None:
        adjacency: Dict[str, List[str]] = defaultdict(list)
        for edge in edges:
            adjacency[edge["source"]].append(edge["target"])
            adjacency[edge["target"]].append(edge["source"])

        centres: Dict[str, Point] = {}
        sides: Dict[str, str] = {}
        for node_id in sorted(outer):
            linked: List[Point] = []
            for other in adjacency.get(node_id, ()):
                if other in boxes:
                    linked.append((boxes[other].cx, boxes[other].cy))
                elif other == boundary_id:
                    linked.append((boundary.cx, boundary.cy))
            if linked:
                centres[node_id] = (
                    sum(point[0] for point in linked) // len(linked),
                    sum(point[1] for point in linked) // len(linked),
                )
                sides[node_id] = ("left" if centres[node_id][0] < boundary.cx
                                  else "right")
            else:
                centres[node_id] = (boundary.right, boundary.cy)
                sides[node_id] = "right"

        base_y = boundary.y + title_height + padding
        for side in ("left", "right"):
            members = [node for node in outer if sides[node] == side]
            members.sort(key=lambda node: (centres[node][1], node))
            # Per-side pitch from the tallest slot on this side, so actor
            # slots wrap columns with the same clearance as plain nodes.
            side_pitch = max((heights[node] for node in members),
                             default=node_height) + gap_y
            side_rows_per_column = max(1, outer_max_height // side_pitch)
            if outer_max_width > 0 and members:
                # Width cap (v2.7, height-aware v2.10): wrap outer columns by
                # width as well as height, but never stack the columns past
                # the scaled hard-viewport height budget (048/052 items 3+4
                # interact) — add columns back instead of growing taller.
                max_columns = max(1, outer_max_width // (node_width + gap_x))
                needed_rows = -(-len(members) // max_columns)
                budget_height = int(
                    BUDGETS.get(level, BUDGETS[2])["hard_height"]
                    * viewport_scale)
                tallest = max(heights[node] for node in members)
                allowed_rows = 1 + max(0, int(
                    (budget_height - margin - base_y - tallest)
                    // side_pitch))
                if needed_rows <= allowed_rows:
                    side_rows_per_column = max(side_rows_per_column,
                                               needed_rows)
                else:
                    columns_needed = -(-len(members) // max(1, allowed_rows))
                    side_rows_per_column = -(-len(members) // columns_needed)
            columns = [members[start:start + side_rows_per_column]
                       for start in range(0, len(members),
                                          side_rows_per_column)]
            # Side-wide row grid: row r is the r-th node of every column;
            # its height is the tallest slot in that row across columns, so
            # row tops (and the routing channels between rows) stay aligned.
            row_heights: Dict[int, int] = {}
            for column in columns:
                for row, node_id in enumerate(column):
                    row_heights[row] = max(row_heights.get(row, 0),
                                           heights[node_id])
            row_y: Dict[int, int] = {}
            y = base_y
            for row in sorted(row_heights):
                row_y[row] = y
                y += row_heights[row] + gap_y
            for col, column in enumerate(columns):
                if side == "left":
                    x = (boundary.x - outside_gap - node_width
                         - col * (node_width + gap_x))
                else:
                    x = (boundary.right + outside_gap
                         + col * (node_width + gap_x))
                column_x[(side, col)] = x
                for row, node_id in enumerate(column):
                    slot_height = heights[node_id]
                    outer_boxes[node_id] = Box(x, row_y[row], node_width,
                                               slot_height)
                    outer_meta[node_id] = (side, col, row, row_y[row],
                                           row_heights[row])

    all_boxes = list(boxes.values()) + list(outer_boxes.values())
    if boundary is not None:
        all_boxes.append(boundary)
    if all_boxes:
        min_x = min(box.x for box in all_boxes)
        min_y = min(box.y for box in all_boxes)
        shift_x = max(0, margin - min_x)
        shift_y = max(0, margin - min_y)
        if shift_x or shift_y:
            def move(box: Box) -> Box:
                return Box(box.x + shift_x, box.y + shift_y,
                           box.width, box.height)
            boxes = {node: move(box) for node, box in boxes.items()}
            outer_boxes = {node: move(box)
                           for node, box in outer_boxes.items()}
            if boundary is not None:
                boundary = move(boundary)

    if boxes:
        inner_top = min(box.y for box in boxes.values())
        inner_bottom = max(box.bottom for box in boxes.values())
        inner_left = min(box.x for box in boxes.values())
        inner_right = max(box.right for box in boxes.values())
    else:
        inner_top = boundary.y + title_height + padding if boundary else margin
        inner_bottom = boundary.bottom - padding if boundary else margin
        inner_left = boundary.x + padding if boundary else margin
        inner_right = boundary.right - padding if boundary else margin

    layer_top = [min(boxes[node].y for node in layer) for layer in layers]
    layer_bottom = [max(boxes[node].bottom for node in layer)
                    for layer in layers]

    channel_below: List[int] = []
    for index in range(len(layers)):
        if index + 1 < len(layers):
            channel_below.append(
                (layer_bottom[index] + layer_top[index + 1]) // 2)
        else:
            limit = (boundary.bottom - padding if boundary
                     else inner_bottom + gap_y)
            channel_below.append((layer_bottom[index] + limit) // 2)
    channel_above: List[int] = []
    for index in range(len(layers)):
        if index > 0:
            channel_above.append(
                (layer_top[index] + layer_bottom[index - 1]) // 2)
        else:
            limit = (boundary.y + title_height + padding if boundary
                     else inner_top - gap_y)
            channel_above.append((layer_top[index] + limit) // 2)

    left_channel = inner_left - gap_x // 2
    right_channel = inner_right + gap_x // 2

    infos: Dict[str, Tuple[Box, Optional[int], str]] = {}
    for node_id, box in boxes.items():
        infos[node_id] = (box, layer_of.get(node_id), "inner")
    for node_id, box in outer_boxes.items():
        infos[node_id] = (box, None, "outer")
    if boundary is not None and boundary_id is not None:
        infos[boundary_id] = (boundary, None, "boundary")

    routes: List[LayoutEdge] = []
    for edge in edges:
        route = _route_edge(
            edge, infos, outer_meta, column_x, boundary,
            channel_above, channel_below, left_channel, right_channel,
            gap_x, gap_y, padding, title_height,
        )
        if route is not None:
            routes.append(route)

    layout_nodes: Dict[str, LayoutNode] = {}
    for node_id, (box, layer, role) in infos.items():
        layout_nodes[node_id] = LayoutNode(
            id=node_id,
            kind=by_id.get(node_id, {}).get("kind", "?"),
            box=box,
            layer=layer if layer is not None else -1,
            role=role,
        )

    if all_boxes:
        width = max(box.right for box in all_boxes) + margin
        height = max(box.bottom for box in all_boxes) + margin
    else:
        width = margin * 2
        height = margin * 2

    return Layout(
        nodes=layout_nodes,
        edges=tuple(routes),
        boundary=boundary,
        width=width,
        height=height,
        margin=margin,
    )
