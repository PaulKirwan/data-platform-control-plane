"""Readability budgets for compiled D4 views."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

BUDGETS: Dict[int, Dict[str, int]] = {
    1: {
        "warn_nodes": 10, "hard_nodes": 20,
        "warn_edges": 20, "hard_edges": 40,
        "hard_width": 2400, "hard_height": 1600,
    },
    2: {
        "warn_nodes": 20, "hard_nodes": 30,
        "warn_edges": 60, "hard_edges": 100,
        "hard_width": 2400, "hard_height": 1600,
    },
    3: {
        "warn_nodes": 15, "hard_nodes": 25,
        "warn_edges": 25, "hard_edges": 50,
        "hard_width": 2400, "hard_height": 1600,
    },
}


def budget_for(level: int,
               override: Optional[Dict[str, Any]] = None) -> Dict[str, int]:
    budget = dict(BUDGETS.get(level, BUDGETS[2]))
    if override:
        for key, value in override.items():
            if key in budget and isinstance(value, int) and value >= 0:
                budget[key] = value
    return budget


def density_findings(level: int, node_count: int, edge_count: int,
                     width: Optional[int] = None,
                     height: Optional[int] = None,
                     override: Optional[Dict[str, Any]] = None,
                     body_size: float = 12.0
                     ) -> List[Tuple[str, str]]:
    """Return (severity, message) density findings for one view."""
    budget = budget_for(level, override)
    # The hard viewport scales with the theme type scale (v2.7): a larger
    # body size legitimately produces taller/wider views.
    viewport_scale = body_size / 12.0
    budget["hard_width"] = int(budget["hard_width"] * viewport_scale)
    budget["hard_height"] = int(budget["hard_height"] * viewport_scale)
    findings: List[Tuple[str, str]] = []
    if node_count > budget["hard_nodes"]:
        findings.append(("error",
                         f"view has {node_count} nodes; hard budget is "
                         f"{budget['hard_nodes']} — split the view"))
    elif node_count > budget["warn_nodes"]:
        findings.append(("warning",
                         f"view has {node_count} nodes; warning budget is "
                         f"{budget['warn_nodes']}"))
    if edge_count > budget["hard_edges"]:
        findings.append(("error",
                         f"view has {edge_count} relationships; hard budget is "
                         f"{budget['hard_edges']} — split or filter the view"))
    elif edge_count > budget["warn_edges"]:
        findings.append(("warning",
                         f"view has {edge_count} relationships; warning budget "
                         f"is {budget['warn_edges']}"))
    if width is not None and height is not None:
        if width > budget["hard_width"] or height > budget["hard_height"]:
            findings.append(("error",
                             f"view is {int(width)}×{int(height)}; hard viewport budget is "
                             f"{budget['hard_width']}×{budget['hard_height']}"))
    return findings
