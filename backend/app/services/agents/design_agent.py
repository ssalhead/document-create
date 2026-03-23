"""Design Agent - Generates visual enhancement directives for PPTX slides.

Produces design_directives that are applied during PPTX assembly (Step 5c).
All enhancements use pure python-pptx XML manipulation — no external dependencies.

Design levels:
  off      → skip entirely
  minimal  → title shadows only
  standard → shadows + accent bars + text highlights + table enhancements
  full     → standard + LLM semantic emphasis + gradients
"""
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


# ── Color utilities ────────────────────────────────────────────────────

def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    """Convert 6-char hex string to (R, G, B) tuple."""
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _rgb_to_hex(r: int, g: int, b: int) -> str:
    """Convert (R, G, B) to 6-char uppercase hex string."""
    return f"{max(0, min(255, r)):02X}{max(0, min(255, g)):02X}{max(0, min(255, b)):02X}"


def _darken(hex_color: str, factor: float = 0.25) -> str:
    """Darken a hex color by the given factor (0..1)."""
    r, g, b = _hex_to_rgb(hex_color)
    return _rgb_to_hex(
        int(r * (1 - factor)),
        int(g * (1 - factor)),
        int(b * (1 - factor)),
    )


def _lighten(hex_color: str, factor: float = 0.4) -> str:
    """Lighten a hex color by the given factor (0..1)."""
    r, g, b = _hex_to_rgb(hex_color)
    return _rgb_to_hex(
        int(r + (255 - r) * factor),
        int(g + (255 - g) * factor),
        int(b + (255 - b) * factor),
    )


# ── Shadow computation ────────────────────────────────────────────────

def _compute_shadow(role: str) -> dict:
    """Return drop-shadow parameters based on shape role."""
    if role == "title":
        return {
            "blur": 50800,       # 4pt blur radius
            "dist": 25400,       # 2pt distance
            "dir": 2700000,      # 270° (bottom-right)
            "color": "000000",
            "alpha": 35,         # 35% opacity
        }
    # Content shapes get a subtler shadow
    return {
        "blur": 38100,           # 3pt
        "dist": 19050,           # 1.5pt
        "dir": 2700000,
        "color": "000000",
        "alpha": 25,
    }


# ── Gradient computation ─────────────────────────────────────────────

def _compute_gradient(base_color: str) -> dict:
    """Derive a two-stop linear gradient from a single base color."""
    return {
        "angle": 5400000,  # 90° top-to-bottom
        "stops": [
            {"pos": 0, "color": base_color},
            {"pos": 100000, "color": _darken(base_color, 0.2)},
        ],
    }


# ── Accent bar ────────────────────────────────────────────────────────

def _build_accent_bar(slide_dims: dict, theme_colors: dict) -> dict | None:
    """Build an accent bar specification positioned below the title area."""
    accent_color = (
        theme_colors.get("accent1")
        or theme_colors.get("dk2")
        or theme_colors.get("dk1")
    )
    if not accent_color:
        return None

    slide_width = slide_dims.get("width", 12192000)  # default 13.33in

    # Bar spans 40% of slide width, positioned at left margin, below title
    bar_width = int(slide_width * 0.4)
    return {
        "type": "accent_bar",
        "left": 457200,        # 0.5in from left
        "top": 1371600,        # 1.5in from top (below typical title)
        "width": bar_width,
        "height": 36000,       # ~0.04in thin bar
        "fill_color": accent_color,
    }


# ── Table enhancements ───────────────────────────────────────────────

def _build_table_enhancement(theme_colors: dict) -> dict:
    """Build alternating row color and header gradient for tables."""
    accent = theme_colors.get("accent1") or theme_colors.get("dk2") or "26247B"
    # Light tint for alternating rows
    alt_color = _lighten(accent, 0.85)

    return {
        "alt_row_color": alt_color,
        "header_gradient": [
            {"pos": 0, "color": accent},
            {"pos": 100000, "color": _darken(accent, 0.15)},
        ],
    }


# ── Text highlights ──────────────────────────────────────────────────

def _build_text_highlights(
    slide_data: dict,
    data_summary: dict | None,
    theme_colors: dict,
) -> dict:
    """Find key metric values in slide content and mark them for highlighting.

    Scans shapes content for numeric patterns that match data_summary key_metrics.
    Returns {shape_name: {"patterns": [{"match": ..., "color": ..., "bold": True}]}}.
    """
    if not data_summary:
        return {}

    key_metrics = data_summary.get("key_metrics", [])
    if not key_metrics:
        return {}

    # Build list of highlight-worthy strings from key_metrics
    highlight_values: list[str] = []
    for metric in key_metrics:
        if isinstance(metric, dict):
            val = metric.get("value")
            if val is not None:
                highlight_values.append(str(val))
        elif isinstance(metric, str):
            highlight_values.append(metric)

    if not highlight_values:
        return {}

    # Pick colors for highlights
    accent1 = theme_colors.get("accent1") or "2E86AB"
    accent2 = theme_colors.get("accent2") or "E63946"
    colors = [accent1, accent2]

    # Scan shapes content
    highlights = {}
    shapes = slide_data.get("shapes", {})
    body = slide_data.get("body", [])

    # Combine all text sources to search
    text_sources: dict[str, str] = {}
    if isinstance(shapes, dict):
        for name, content in shapes.items():
            if isinstance(content, list):
                text_sources[name] = " ".join(str(c) for c in content)
            else:
                text_sources[name] = str(content)

    # Also check body text (we'll use a virtual shape name)
    if body:
        body_text = " ".join(str(b) for b in body) if isinstance(body, list) else str(body)
        text_sources["__body__"] = body_text

    for shape_name, text in text_sources.items():
        patterns = []
        for i, value in enumerate(highlight_values):
            if value in text:
                patterns.append({
                    "match": value,
                    "color": colors[i % len(colors)],
                    "bold": True,
                })
        if patterns:
            highlights[shape_name] = {"patterns": patterns}

    return highlights


# ── Slide directive builder ──────────────────────────────────────────

def _get_shape_role(shape_info: dict) -> str:
    """Determine the role of a shape (title, subtitle, body, table, other)."""
    ph_idx = shape_info.get("placeholder_idx")
    if ph_idx == 0:
        return "title"
    if ph_idx == 1:
        return "subtitle"
    if ph_idx is not None and ph_idx >= 2:
        return "body"
    if shape_info.get("has_table"):
        return "table"
    # Heuristic: large font = title-ish
    text_content = shape_info.get("text_content", [])
    for para in text_content:
        for run in para.get("runs", []):
            fs = run.get("font_size")
            if fs and fs >= 240000:
                return "title"
    return "other"


def _build_slide_directive(
    slide_data: dict,
    slide_idx: int,
    template_slides: list[dict],
    theme_colors: dict,
    slide_dims: dict,
    data_summary: dict | None,
    level: str,
) -> dict:
    """Build design directives for a single slide."""
    directive: dict[str, Any] = {}

    # Determine if this is a clone or layout slide
    clone_from = slide_data.get("clone_from")
    is_clone = clone_from is not None
    mode = "clone" if is_clone else "layout"

    # Get template shape info for the source slide
    source_idx = clone_from if is_clone else None
    template_shapes = []
    if source_idx is not None and source_idx < len(template_slides):
        template_shapes = template_slides[source_idx].get("shapes", [])

    # ── Shape enhancements (shadow) ───────────────────────────────
    shape_enhancements = {}

    if level in ("minimal", "standard", "full"):
        # Apply shadows to title shapes
        for shape_info in template_shapes:
            role = _get_shape_role(shape_info)
            name = shape_info.get("name", "")
            if not name:
                continue

            if role == "title":
                shape_enhancements[name] = {
                    "shadow": _compute_shadow("title"),
                }
            elif level in ("standard", "full") and role in ("body", "subtitle"):
                shape_enhancements[name] = {
                    "shadow": _compute_shadow("content"),
                }

    # ── Gradients (full level only) ───────────────────────────────
    if level == "full" and template_shapes:
        for shape_info in template_shapes:
            role = _get_shape_role(shape_info)
            name = shape_info.get("name", "")
            if not name:
                continue
            if role == "title":
                accent = theme_colors.get("accent1") or theme_colors.get("dk2")
                if accent:
                    enhancements = shape_enhancements.setdefault(name, {})
                    enhancements["fill_gradient"] = _compute_gradient(accent)

    if shape_enhancements:
        directive["shape_enhancements"] = shape_enhancements

    # ── Decorative shapes (layout mode only) ──────────────────────
    if not is_clone and level in ("standard", "full"):
        decorative = []
        # Add accent bar on first slide and content slides
        accent_bar = _build_accent_bar(slide_dims, theme_colors)
        if accent_bar and slide_idx == 0:
            decorative.append(accent_bar)
        if decorative:
            directive["decorative_shapes"] = decorative

    # ── Table enhancements ────────────────────────────────────────
    if level in ("standard", "full"):
        has_table = slide_data.get("table") is not None
        # Also check template shapes for tables
        if not has_table:
            has_table = any(s.get("has_table") for s in template_shapes)
        if has_table:
            directive["table_enhancements"] = _build_table_enhancement(theme_colors)

    # ── Text highlights ───────────────────────────────────────────
    if level in ("standard", "full"):
        text_hl = _build_text_highlights(slide_data, data_summary, theme_colors)
        if text_hl:
            directive["text_highlights"] = text_hl

    return directive


# ── LLM semantic emphasis (full level only) ──────────────────────────

def _llm_emphasis_map(ai_content: dict, data_summary: dict | None) -> dict[int, str]:
    """Ask LLM which slides deserve the most visual emphasis.

    Returns {slide_index: "high"|"medium"|"low"}.
    Only called when design_level="full".
    """
    from app.config import settings
    from app.services.llm_client import LLMClient

    provider = settings.DESIGN_AGENT_PROVIDER or settings.LLM_PROVIDER
    model = settings.DESIGN_AGENT_MODEL or None

    try:
        client = LLMClient(provider=provider, model_id=model)
    except Exception as e:
        logger.warning("Could not init LLM for design emphasis: %s", e)
        return {}

    slides = ai_content.get("slides", [])
    slide_summaries = []
    for i, s in enumerate(slides):
        title = s.get("title", f"Slide {i}")
        has_table = bool(s.get("table"))
        has_chart = bool(s.get("chart"))
        slide_summaries.append(
            f"Slide {i}: \"{title}\" (table={has_table}, chart={has_chart})"
        )

    system_prompt = (
        "You are a presentation design advisor. Given slide summaries and key data metrics, "
        "determine the visual emphasis level for each slide. "
        "Return JSON: {\"emphasis\": {\"0\": \"high\", \"1\": \"medium\", ...}}\n"
        "Rules:\n"
        "- Title/cover slides: high\n"
        "- Slides with key findings or important metrics: high\n"
        "- Supporting detail slides: medium\n"
        "- Appendix or reference slides: low"
    )

    metrics_text = ""
    if data_summary:
        metrics = data_summary.get("key_metrics", [])
        if metrics:
            metrics_text = f"\nKey metrics: {metrics[:10]}"

    user_prompt = f"Slides:\n" + "\n".join(slide_summaries) + metrics_text

    try:
        result = client.generate_json(system_prompt, user_prompt, max_tokens=1024)
        emphasis = result.get("emphasis", {})
        return {int(k): v for k, v in emphasis.items()}
    except Exception as e:
        logger.warning("LLM emphasis map failed: %s", e)
        return {}


# ── Main entry point ─────────────────────────────────────────────────

def generate_design_directives(
    ai_content: dict,
    style_analysis: dict,
    style_profile: dict,
    data_summary: dict | None,
    design_level: str = "standard",
) -> dict:
    """Generate design directives for all slides.

    Args:
        ai_content: Content agent output with "slides" key
        style_analysis: Template style analysis (theme colors, fonts, slide dims)
        style_profile: Extracted style profile (role-based styles)
        data_summary: Data agent output (key_metrics for text highlighting)
        design_level: "off", "minimal", "standard", or "full"

    Returns:
        {"slide_directives": {0: {...}, 1: {...}, ...}}
    """
    if design_level == "off":
        logger.info("Design agent: level=off, skipping")
        return {"slide_directives": {}}

    slides = ai_content.get("slides", [])
    if not slides:
        return {"slide_directives": {}}

    theme_colors = style_analysis.get("theme_colors", {})
    template_slides = style_analysis.get("slides", [])
    slide_dims = {
        "width": style_analysis.get("slide_width", 12192000),
        "height": style_analysis.get("slide_height", 6858000),
    }

    # LLM emphasis map (full level only)
    emphasis_map: dict[int, str] = {}
    if design_level == "full":
        emphasis_map = _llm_emphasis_map(ai_content, data_summary)
        logger.info("LLM emphasis map: %s", emphasis_map)

    # Build per-slide directives
    slide_directives: dict[int, dict] = {}
    for idx, slide_data in enumerate(slides):
        directive = _build_slide_directive(
            slide_data, idx, template_slides,
            theme_colors, slide_dims, data_summary,
            level=design_level,
        )

        # Apply emphasis adjustments for full level
        if emphasis_map and idx in emphasis_map:
            emphasis = emphasis_map[idx]
            if emphasis == "high":
                # Strengthen shadows
                for name, enh in directive.get("shape_enhancements", {}).items():
                    if "shadow" in enh:
                        enh["shadow"]["blur"] = int(enh["shadow"]["blur"] * 1.3)
                        enh["shadow"]["alpha"] = min(50, enh["shadow"]["alpha"] + 10)
            elif emphasis == "low":
                # Remove decorative shapes for low-emphasis slides
                directive.pop("decorative_shapes", None)

        if directive:
            slide_directives[idx] = directive

    logger.info(
        "Design directives generated: level=%s, %d/%d slides enhanced",
        design_level, len(slide_directives), len(slides),
    )
    return {"slide_directives": slide_directives}
