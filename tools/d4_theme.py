"""D4 v1.1 diagram theme loading and resolution.

The built-in `default` theme reproduces the v1.0 visual contract. A project theme
is a YAML file referenced from `d4.config.yaml`:

    theme: ./themes/acme.yaml

Theme files may override palette, typography, layout, edge, shape, and canvas
tokens. Semantic invariants (ID badges, anatomy, status suffixes, async dashes,
cross-boundary alerts) are enforced by the compiler/linter contracts, not by the
theme file.
"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Optional

import jsonschema
import yaml

THEME_VERSION = "1.0"
THEME_FILENAME = "d4.theme.yaml"
DEFAULT_THEME_NAME = "default"
SCHEMA_PATH = Path(__file__).resolve().parent.parent / "schema" / "d4-theme.schema.json"


class ThemeError(Exception):
    """A malformed or unusable D4 theme file."""


DEFAULT_THEME: dict[str, Any] = {
    "theme_version": THEME_VERSION,
    "name": DEFAULT_THEME_NAME,
    "palette": {
        "system_boundary": {
            "fill": "#F8FAFC", "stroke": "#94A3B8", "text": "#1E293B",
            "border_width": 1.5,
        },
        "container": {
            "fill": "#EFF6FF", "stroke": "#60A5FA", "text": "#1D4ED8",
            "border_width": 1.5,
        },
        "datastore": {
            "fill": "#EEF2FF", "stroke": "#818CF8", "text": "#3730A3",
            "border_width": 1.5,
        },
        "queue": {
            "fill": "#FFF1F2", "stroke": "#FB7185", "text": "#BE123C",
            "border_width": 1.5,
        },
        "cache": {
            "fill": "#F0FDFA", "stroke": "#2DD4BF", "text": "#0F766E",
            "border_width": 1.5,
        },
        "component": {
            "fill": "#F8FAFC", "stroke": "#38BDF8", "text": "#0369A1",
            "border_width": 1.25,
        },
        "external": {
            "fill": "#E2E8F0", "stroke": "#94A3B8", "text": "#334155",
            "border_width": 1.5,
        },
        "person_internal": {
            "fill": "#EFF6FF", "stroke": "#60A5FA", "text": "#1D4ED8",
            "border_width": 1.5,
        },
        "person_external": {
            "fill": "#FFFBEB", "stroke": "#FBBF24", "text": "#B45309",
            "border_width": 1.5,
        },
        "deprecated": {
            "fill": "#F8FAFC", "stroke": "#CBD5E1", "text": "#64748B",
            "border_width": 1.5,
        },
        "cross_boundary": {
            "stroke": "#DC2626", "text": "#DC2626", "width": 1.5,
        },
    },
    "typography": {
        "font_family": [
            "Inter", "Segoe UI", "Roboto", "Helvetica Neue", "Arial",
            "sans-serif",
        ],
        "title_size": 14,
        "body_size": 12,
        "code_size": 11,
        "title_weight": 700,
    },
    "layout": {
        "node_width": 240,
        "node_height": 100,
        "gap_x": 40,
        "gap_y": 60,
        "boundary_padding": 40,
        "outside_x": 680,
        "outside_gap": 60,
        "max_layer_width": 1600,
        "outer_max_height": 1200,
        "label_max_chars": 36,
        "label_max_lines": 3,
        "label_max_action_chars": 72,
    },
    "edges": {
        "routing": "orthogonal",
        "rounded": True,
        "sync_arrow": "filled",
        "async_arrow": "open",
        "async_dash": "4 2",
    },
    "shapes": {
        "container": "rounded_rectangle",
        "datastore": "cylinder",
        "queue": "hexagon",
        "cache": "cylinder",
        "component": "rounded_rectangle",
        "external": "rounded_rectangle",
        "person": "actor",
        "system_boundary": "boundary",
    },
    "canvas": {
        "background": "#F8FAFC",
    },
}


def default_theme() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_THEME)


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def _load_schema() -> dict[str, Any]:
    if not SCHEMA_PATH.is_file():
        raise ThemeError(f"theme schema not found: {SCHEMA_PATH}")
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def load_theme(path: str | Path | None) -> dict[str, Any]:
    """Load a theme file, validate it, and merge it over the default."""
    if path is None:
        return default_theme()

    theme_path = Path(path).expanduser().resolve()
    if not theme_path.is_file():
        raise ThemeError(f"theme file not found: {theme_path}")
    try:
        data = yaml.safe_load(theme_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise ThemeError(f"cannot read {theme_path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ThemeError(f"{theme_path} must contain a mapping")

    try:
        jsonschema.validate(data, _load_schema())
    except jsonschema.SchemaError as exc:
        raise ThemeError(f"invalid theme schema: {exc.message}") from exc
    except jsonschema.ValidationError as exc:
        location = ".".join(str(part) for part in exc.absolute_path)
        where = f" at {location}" if location else ""
        raise ThemeError(f"{theme_path}: {exc.message}{where}") from exc

    version = str(data.get("theme_version", ""))
    if version.split(".", 1)[0] != THEME_VERSION.split(".", 1)[0]:
        raise ThemeError(
            f"{theme_path}: theme_version {version!r}; expected {THEME_VERSION}"
        )
    extends = data.get("extends", "default")
    if extends != "default":
        raise ThemeError(
            f"{theme_path}: only 'extends: default' is supported in v1.1"
        )
    if not data.get("name"):
        raise ThemeError(f"{theme_path}: theme name is required")

    override = {key: value for key, value in data.items() if key != "extends"}
    resolved = _merge(DEFAULT_THEME, override)
    validate_theme_semantics(resolved)
    return resolved


def _relative_luminance(color: str) -> float:
    value = color.lstrip("#")
    channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.03928 else (
            (channel + 0.055) / 1.055
        ) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def contrast_ratio(foreground: str, background: str) -> float:
    light, dark = sorted(
        (_relative_luminance(foreground), _relative_luminance(background)),
        reverse=True,
    )
    return (light + 0.05) / (dark + 0.05)


def validate_theme_semantics(theme: dict[str, Any],
                             minimum_contrast: float = 3.0) -> None:
    """Reject themes that erase semantic distinctions or fail contrast."""
    palette = theme["palette"]
    canvas = theme["canvas"]["background"]
    for name, style in palette.items():
        if name == "cross_boundary":
            for field in ("stroke", "text"):
                ratio = contrast_ratio(style[field], canvas)
                if ratio < minimum_contrast:
                    raise ThemeError(
                        f"theme palette.{name}.{field} {style[field]} has "
                        f"contrast {ratio:.2f}:1 against canvas {canvas}; "
                        f"minimum {minimum_contrast:.1f}:1"
                    )
            continue
        if name == "id_text":
            # Secondary ID badge colour must stay distinguishable from the
            # canvas/label background.
            ratio = contrast_ratio(style, canvas)
            if ratio < minimum_contrast:
                raise ThemeError(
                    f"theme palette.id_text {style} has contrast "
                    f"{ratio:.2f}:1 against canvas {canvas}; minimum "
                    f"{minimum_contrast:.1f}:1"
                )
            continue
        if "fill" not in style or "text" not in style:
            continue
        ratio = contrast_ratio(style["text"], style["fill"])
        if ratio < minimum_contrast:
            raise ThemeError(
                f"theme palette.{name}.text {style['text']} has contrast "
                f"{ratio:.2f}:1 against fill {style['fill']}; "
                f"minimum {minimum_contrast:.1f}:1"
            )


def theme_name(theme: dict[str, Any]) -> str:
    return str(theme.get("name", DEFAULT_THEME_NAME))


def theme_sha256(theme: dict[str, Any]) -> str:
    canonical = json.dumps(
        theme, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def is_default_theme(theme: dict[str, Any]) -> bool:
    return theme == DEFAULT_THEME


def resolve_theme_path(config_theme: Optional[str],
                       cli_theme: Optional[str]) -> Optional[str]:
    """CLI theme overrides the config theme; both are optional."""
    if cli_theme:
        return cli_theme
    return config_theme


def _get(theme: dict[str, Any], path: tuple[str, ...]) -> Any:
    value: Any = theme
    for part in path:
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    return value


def _changed(theme: dict[str, Any], path: tuple[str, ...]) -> bool:
    return _get(theme, path) != _get(DEFAULT_THEME, path)


def theme_support_warnings(theme: dict[str, Any], target: str) -> list[str]:
    """Report theme tokens a renderer cannot express, instead of failing silently."""
    if is_default_theme(theme):
        return []
    warnings: list[str] = []
    mermaid_family = target in ("mermaid", "markdown", "architecture-index")
    if mermaid_family:
        if _changed(theme, ("layout",)):
            warnings.append("layout tokens are not applied to Mermaid")
        if _changed(theme, ("shapes",)):
            warnings.append("shape tokens are not applied to Mermaid")
        if any(_changed(theme, ("edges", key)) for key in
               ("routing", "rounded", "sync_arrow", "async_dash",
                "stroke", "width", "label_background", "label_border")):
            warnings.append("edge routing/arrow tokens are not applied to Mermaid")
        if _changed(theme, ("canvas", "background")):
            warnings.append("canvas background is not applied to Mermaid")
        if any(_changed(theme, ("typography", key)) for key in
               ("title_size", "body_size", "code_size", "title_weight",
                "id_size")):
            warnings.append("only font_family is applied to Mermaid typography")
        if _changed(theme, ("palette", "id_text")):
            warnings.append("ID text colour is not applied to Mermaid")
    elif target == "plantuml":
        if _changed(theme, ("layout",)):
            warnings.append("layout tokens are not applied to PlantUML")
        if any(_changed(theme, ("palette", key, "border_width"))
               for key in theme["palette"] if key != "cross_boundary"):
            warnings.append("element border widths are not applied to PlantUML")
        if any(_changed(theme, ("edges", key)) for key in
               ("routing", "rounded", "sync_arrow", "async_dash",
                "stroke", "width", "label_background", "label_border")):
            warnings.append("edge routing/arrow tokens are not applied to PlantUML")
        if (_changed(theme, ("palette", "id_text"))
                or _changed(theme, ("typography", "id_size"))):
            warnings.append("anatomy tokens are not applied to PlantUML")
    elif target == "structurizr":
        if _changed(theme, ("layout",)):
            warnings.append("layout tokens are not applied to Structurizr")
        if any(_changed(theme, ("palette", key, "border_width"))
               for key in theme["palette"] if key != "cross_boundary"):
            warnings.append("element border widths are not applied to Structurizr")
        if _changed(theme, ("typography",)):
            warnings.append("typography tokens are not applied to Structurizr")
        if any(_changed(theme, ("edges", key)) for key in
               ("routing", "rounded", "sync_arrow", "async_dash",
                "stroke", "width", "label_background", "label_border")):
            warnings.append("edge routing/arrow tokens are not applied to Structurizr")
    return warnings


def load_resolved_theme(config_theme: Optional[str],
                        cli_theme: Optional[str]) -> dict[str, Any]:
    path = resolve_theme_path(config_theme, cli_theme)
    return load_theme(path)
