"""Style Agent - Analyzes PPTX template structure and styling (no LLM required)."""
import logging
from collections import Counter
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu

logger = logging.getLogger(__name__)


def analyze_pptx_style(file_path: str) -> dict:
    """Extract style information from a PPTX template file."""
    prs = Presentation(file_path)

    result = {
        "slide_width": prs.slide_width,
        "slide_height": prs.slide_height,
        "slide_count": len(prs.slides),
        "slide_layouts": _extract_layouts(prs),
        "slides": _extract_slides(prs),
        "theme_colors": _extract_theme_colors(prs),
        "fonts": _extract_fonts(prs),
    }

    logger.info(
        "Style analysis complete: %d slides, %d layouts",
        result["slide_count"],
        len(result["slide_layouts"]),
    )
    return result


def _extract_layouts(prs: Presentation) -> list[dict]:
    """Extract available slide layouts from the presentation."""
    layouts = []
    for idx, layout in enumerate(prs.slide_layouts):
        placeholders = []
        for ph in layout.placeholders:
            placeholders.append({
                "idx": ph.placeholder_format.idx,
                "type": str(ph.placeholder_format.type),
                "name": ph.name,
                "left": ph.left,
                "top": ph.top,
                "width": ph.width,
                "height": ph.height,
            })
        layouts.append({
            "index": idx,
            "name": layout.name,
            "placeholders": placeholders,
        })
    return layouts


def _extract_shape_info(shape, group_name: str | None = None) -> dict:
    """Extract info from a single shape (used for both top-level and group children)."""
    shape_info = {
        "name": shape.name,
        "shape_type": str(shape.shape_type),
        "left": shape.left,
        "top": shape.top,
        "width": shape.width,
        "height": shape.height,
        "has_text": shape.has_text_frame,
        "has_table": shape.has_table,
        "has_chart": shape.has_chart if hasattr(shape, "has_chart") else False,
    }
    if group_name:
        shape_info["group_name"] = group_name

    try:
        if shape.placeholder_format is not None:
            shape_info["placeholder_idx"] = shape.placeholder_format.idx
    except ValueError:
        pass  # shape is not a placeholder

    if shape.has_text_frame:
        text_info = []
        for para in shape.text_frame.paragraphs:
            para_info = {"text": para.text, "runs": []}
            for run in para.runs:
                run_info = {"text": run.text}
                font = run.font
                if font.name:
                    run_info["font_name"] = font.name
                if font.size:
                    run_info["font_size"] = font.size
                if font.bold is not None:
                    run_info["bold"] = font.bold
                if font.italic is not None:
                    run_info["italic"] = font.italic
                try:
                    color_type = font.color.type
                    if color_type is not None:
                        try:
                            run_info["color"] = str(font.color.rgb)
                        except AttributeError:
                            try:
                                run_info["theme_color"] = str(font.color.theme_color)
                            except AttributeError:
                                pass
                except Exception:
                    pass
                para_info["runs"].append(run_info)
            text_info.append(para_info)
        shape_info["text_content"] = text_info

    return shape_info


def _extract_slides(prs: Presentation) -> list[dict]:
    """Extract structure of existing slides."""
    slides = []
    for slide_idx, slide in enumerate(prs.slides):
        slide_info = {
            "index": slide_idx,
            "layout_name": slide.slide_layout.name if slide.slide_layout else None,
            "shapes": [],
        }

        non_placeholder_text_shapes = 0
        named_text_shapes = []

        for shape in slide.shapes:
            shape_info = _extract_shape_info(shape)
            slide_info["shapes"].append(shape_info)

            # Track non-placeholder text shapes for slide_type classification
            is_placeholder = "placeholder_idx" in shape_info
            if shape_info.get("has_text") and not is_placeholder:
                full_text = " ".join(
                    p.get("text", "") for p in shape_info.get("text_content", [])
                ).strip()
                if full_text:
                    non_placeholder_text_shapes += 1
                    named_text_shapes.append({
                        "name": shape.name,
                        "text_preview": full_text[:80],
                        "left": shape.left,
                        "top": shape.top,
                        "width": shape.width,
                        "height": shape.height,
                    })

            # Recurse into GroupShape children
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                try:
                    for child in shape.shapes:
                        child_info = _extract_shape_info(child, group_name=shape.name)
                        slide_info["shapes"].append(child_info)

                        child_is_ph = "placeholder_idx" in child_info
                        if child_info.get("has_text") and not child_is_ph:
                            child_text = " ".join(
                                p.get("text", "") for p in child_info.get("text_content", [])
                            ).strip()
                            if child_text:
                                non_placeholder_text_shapes += 1
                                named_text_shapes.append({
                                    "name": f"{shape.name}/{child.name}",
                                    "text_preview": child_text[:80],
                                    "left": child.left,
                                    "top": child.top,
                                    "width": child.width,
                                    "height": child.height,
                                    "group_name": shape.name,
                                })
                except Exception as e:
                    logger.debug("Could not iterate group shape '%s': %s", shape.name, e)

        # Classify slide type
        slide_info["slide_type"] = (
            "shape_based" if non_placeholder_text_shapes >= 2 else "placeholder_based"
        )
        slide_info["named_text_shapes"] = named_text_shapes

        slides.append(slide_info)
    return slides


def _extract_theme_colors(prs: Presentation) -> dict:
    """Extract theme colors from the slide master XML."""
    colors = {}
    try:
        master = prs.slide_masters[0]
        nsmap = {
            "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
        }
        theme_xml = master.element.find(
            ".//a:theme", nsmap
        )
        if theme_xml is None:
            # Try to get from the theme part
            for rel in master.part.rels.values():
                if "theme" in rel.reltype:
                    theme_element = rel.target_part.element
                    color_scheme = theme_element.find(".//a:clrScheme", nsmap)
                    if color_scheme is not None:
                        for child in color_scheme:
                            tag = etree.QName(child.tag).localname
                            val_elem = child.find("a:srgbClr", nsmap)
                            if val_elem is not None:
                                colors[tag] = val_elem.get("val", "")
                            else:
                                sys_elem = child.find("a:sysClr", nsmap)
                                if sys_elem is not None:
                                    colors[tag] = sys_elem.get("lastClr", "")
                    break
    except Exception as e:
        logger.warning("Failed to extract theme colors: %s", e)
    return colors


def _extract_fonts(prs: Presentation) -> list[str]:
    """Extract unique font names used across the presentation."""
    fonts = set()
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    for run in para.runs:
                        if run.font.name:
                            fonts.add(run.font.name)
    return sorted(fonts)


def extract_style_profile(style_analysis: dict) -> dict:
    """Extract a role-based style profile from the style analysis.

    Classifies shapes by role (title/subtitle/body) using placeholder_idx
    and font_size heuristics, then picks the most common style for each role.
    """
    role_styles: dict[str, list[dict]] = {
        "title": [],
        "subtitle": [],
        "body": [],
    }

    for slide in style_analysis.get("slides", []):
        for shape in slide.get("shapes", []):
            if not shape.get("has_text"):
                continue
            text_content = shape.get("text_content", [])
            ph_idx = shape.get("placeholder_idx")

            # Collect run-level styles from this shape
            for para in text_content:
                for run in para.get("runs", []):
                    if not run.get("text", "").strip():
                        continue
                    style_entry = {}
                    if "font_name" in run:
                        style_entry["font_name"] = run["font_name"]
                    if "font_size" in run:
                        style_entry["font_size"] = run["font_size"]
                    if "bold" in run:
                        style_entry["bold"] = run["bold"]
                    if "color" in run:
                        style_entry["color"] = run["color"]
                    elif "theme_color" in run:
                        style_entry["theme_color"] = run["theme_color"]

                    if not style_entry:
                        continue

                    # Classify by placeholder idx or font size
                    role = _classify_role(ph_idx, run.get("font_size"))
                    role_styles[role].append(style_entry)

    # Pick most common style for each role
    profile = {}
    for role, entries in role_styles.items():
        profile[role] = _pick_most_common_style(entries)

    # Build table styles from body style as fallback
    body_style = profile.get("body", {})
    profile["table_header"] = {
        "font_name": body_style.get("font_name"),
        "font_size": int(body_style["font_size"] * 0.85) if body_style.get("font_size") else None,
        "color": "FFFFFF",
        "bold": True,
    }
    # Derive fill_color from title color or theme
    title_color = profile.get("title", {}).get("color")
    theme_colors = style_analysis.get("theme_colors", {})
    header_fill = title_color or theme_colors.get("dk2") or theme_colors.get("dk1") or "26247B"
    profile["table_header"]["fill_color"] = header_fill

    profile["table_cell"] = {
        "font_name": body_style.get("font_name"),
        "font_size": int(body_style["font_size"] * 0.77) if body_style.get("font_size") else None,
        "color": body_style.get("color", "000000"),
        "bold": False,
    }

    profile["theme_colors"] = theme_colors

    logger.info("Style profile extracted: %s", {k: bool(v) for k, v in profile.items()})
    return profile


def _classify_role(placeholder_idx: int | None, font_size: int | None) -> str:
    """Classify a run into title/subtitle/body role."""
    if placeholder_idx is not None:
        if placeholder_idx == 0:
            return "title"
        if placeholder_idx == 1:
            return "subtitle"
        return "body"

    # Heuristic based on font size (EMU units)
    if font_size is not None:
        if font_size >= 240000:  # ~19pt+
            return "title"
        if font_size >= 180000:  # ~14pt+
            return "subtitle"
    return "body"


def _pick_most_common_style(entries: list[dict]) -> dict:
    """Pick the most common value for each style attribute."""
    if not entries:
        return {}

    result = {}
    for key in ("font_name", "font_size", "bold", "color"):
        values = [e[key] for e in entries if key in e]
        if values:
            counter = Counter(values)
            result[key] = counter.most_common(1)[0][0]
    return result
