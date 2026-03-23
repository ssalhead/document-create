"""PowerPoint generator - AI content-based PPTX assembly.

Takes structured slide content JSON from Content Agent and assembles
a PPTX file using the template's layouts and styling.
"""
import copy
import io
import logging
from typing import Any

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.shapes import MSO_SHAPE, MSO_SHAPE_TYPE
from pptx.util import Emu, Inches, Pt

from app.services.generators.base import BaseGenerator

logger = logging.getLogger(__name__)

_DML_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_PML_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"


class PptxGenerator(BaseGenerator):
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        """Generate PPTX from AI content JSON.

        Args:
            template_path: Path to the template PPTX (used for layouts/styling)
            data: AI-generated content dict with "slides" key
            output_path: Where to save the output file
        """
        slides_content = data.get("slides", [])
        style_profile = data.get("style_profile", {})
        report_name = data.get("report_name", "")
        design_directives = data.get("design_directives", {})
        slide_directives = design_directives.get("slide_directives", {})

        if not slides_content:
            logger.warning("No slides in content data, saving template as-is")
            prs = Presentation(template_path)
            prs.save(output_path)
            return output_path

        # Check if any slide uses Clone Mode
        has_clone = any(s.get("clone_from") is not None for s in slides_content)

        # Create a clean presentation from template (no orphan slides)
        prs = self._create_clean_presentation(template_path)

        # Load source presentation for clone operations
        source_prs = Presentation(template_path) if has_clone else None

        # Build slides from AI content
        for idx, slide_data in enumerate(slides_content):
            # Override first slide title with report_name
            if idx == 0 and report_name:
                slide_data = {**slide_data, "title": report_name}

            # Get design directives for this slide (keys may be int or str)
            directives = slide_directives.get(idx) or slide_directives.get(str(idx)) or {}

            if slide_data.get("clone_from") is not None and source_prs:
                self._add_cloned_slide(prs, source_prs, slide_data, style_profile, directives)
            else:
                self._add_content_slide(prs, slide_data, style_profile, directives)

        prs.save(output_path)
        logger.info("PPTX generated: %d slides -> %s", len(slides_content), output_path)
        return output_path

    # ── Presentation creation ──────────────────────────────────────

    def _create_clean_presentation(self, template_path: str) -> Presentation:
        """Create a clean presentation that inherits template layouts/theme
        but contains no slides.

        Instead of removing slides (which leaves orphan parts in the ZIP),
        we save the template to a buffer, reload it, and remove slides
        via the python-pptx XML API only — which guarantees a clean ZIP
        on the next save.
        """
        # Load template into memory buffer to break file-handle ties
        with open(template_path, "rb") as f:
            buf = io.BytesIO(f.read())

        prs = Presentation(buf)

        # Remove all slides by clearing the sldIdLst and dropping rels.
        # When we later call prs.save(), python-pptx only writes parts that
        # are still referenced — orphan slide parts are NOT included.
        slide_id_list = prs.slides._sldIdLst
        for sldId in list(slide_id_list):
            rId = sldId.get(
                "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
            )
            if rId and rId in prs.part.rels:
                prs.part.drop_rel(rId)
            slide_id_list.remove(sldId)

        # Save to a new buffer and re-open — this produces a clean ZIP
        # without any orphan slide XML files.
        clean_buf = io.BytesIO()
        prs.save(clean_buf)
        clean_buf.seek(0)

        return Presentation(clean_buf)

    # ── Style helpers ──────────────────────────────────────────────

    def _apply_font_style(self, font, style: dict):
        """Apply a style dict to a Font object."""
        font_name = style.get("font_name")
        if font_name:
            font.name = font_name
            # Set East Asian font for Korean typefaces via lxml
            self._set_ea_font(font, font_name)
        if style.get("font_size"):
            font.size = style["font_size"]  # EMU units
        if style.get("bold") is not None:
            font.bold = style["bold"]
        if style.get("color"):
            try:
                font.color.rgb = RGBColor.from_string(style["color"])
            except (ValueError, AttributeError):
                pass

    @staticmethod
    def _set_ea_font(font, font_name: str):
        """Set East Asian (<a:ea>) typeface on a font's run properties."""
        try:
            rPr = font._element
            ea = rPr.find(f'{{{_DML_NS}}}ea')
            if ea is None:
                ea = etree.SubElement(rPr, f'{{{_DML_NS}}}ea')
            ea.set('typeface', font_name)
        except Exception:
            pass

    def _set_styled_text(self, text_frame, text: str, style: dict):
        """Set styled text on a TextFrame using run-level formatting."""
        text_frame.clear()
        para = text_frame.paragraphs[0]
        run = para.add_run()
        run.text = text
        self._apply_font_style(run.font, style)

    # ── Clone Mode (XML-level approach, inspired by document-skills) ──

    @staticmethod
    def _find_layout_by_name(prs: Presentation, layout_name: str):
        """Find a slide layout by name, falling back to first layout."""
        for layout in prs.slide_layouts:
            if layout.name == layout_name:
                return layout
        return prs.slide_layouts[0]

    def _clone_slide(self, target_prs: Presentation, source_prs: Presentation, slide_index: int):
        """Clone slide via full XML deep-copy with relationship preservation.

        Unlike the previous spTree-only copy, this copies the entire <p:cSld>
        element (background + shape tree), color map overrides, transitions,
        and ALL non-layout relationships (images, charts, OLE objects, etc.).
        """
        if slide_index < 0 or slide_index >= len(source_prs.slides):
            logger.warning("clone_from index %d out of range, falling back to 0", slide_index)
            slide_index = 0

        source_slide = source_prs.slides[slide_index]
        layout_name = source_slide.slide_layout.name if source_slide.slide_layout else ""

        target_layout = self._find_layout_by_name(target_prs, layout_name)
        new_slide = target_prs.slides.add_slide(target_layout)

        # ── Replace entire cSld (common slide data) ─────────────────
        # Preserves background, shape tree, and any other slide-level XML
        src_cSld = source_slide._element.find(f'{{{_PML_NS}}}cSld')
        tgt_cSld = new_slide._element.find(f'{{{_PML_NS}}}cSld')
        if src_cSld is not None and tgt_cSld is not None:
            parent = new_slide._element
            idx = list(parent).index(tgt_cSld)
            parent.remove(tgt_cSld)
            parent.insert(idx, copy.deepcopy(src_cSld))

        # ── Invalidate python-pptx lazyproperty caches ───────────────
        # add_slide() triggers lazyproperty caching of shapes/placeholders
        # based on the LAYOUT's spTree.  After cSld replacement, these
        # caches point to the old (now-detached) spTree.  Popping them
        # from __dict__ forces re-evaluation on next access.
        new_slide.__dict__.pop('shapes', None)
        new_slide.__dict__.pop('placeholders', None)

        # ── Copy optional slide-level elements ──────────────────────
        for tag in ('clrMapOvr', 'transition', 'timing'):
            src_elem = source_slide._element.find(f'{{{_PML_NS}}}{tag}')
            if src_elem is not None:
                existing = new_slide._element.find(f'{{{_PML_NS}}}{tag}')
                if existing is not None:
                    new_slide._element.remove(existing)
                new_slide._element.append(copy.deepcopy(src_elem))

        # ── Copy ALL relationships ──────────────────────────────────
        existing_rIds = {rel.rId for rel in new_slide.part.rels.values()}
        for rel in source_slide.part.rels.values():
            if rel.rId in existing_rIds:
                continue
            # Layout rel is already set by add_slide
            if 'slideLayout' in rel.reltype:
                continue
            try:
                if rel.is_external:
                    new_slide.part.rels.add_relationship(
                        rel.reltype, rel.target_ref, rel.rId, is_external=True,
                    )
                else:
                    new_slide.part.rels.add_relationship(
                        rel.reltype, rel.target_part, rel.rId,
                    )
            except Exception as e:
                logger.debug("Could not copy relationship %s (%s): %s", rel.rId, rel.reltype, e)

        return new_slide

    def _add_cloned_slide(self, prs: Presentation, source_prs: Presentation,
                          slide_data: dict, style_profile: dict,
                          directives: dict | None = None):
        """Add slide by cloning from template with XML-level text replacement.

        All text shapes are cleared first to prevent template content from
        surviving.  Only shapes explicitly listed in slide_data["shapes"]
        receive new content; the rest stay blank (formatting preserved).
        """
        clone_idx = slide_data["clone_from"]
        slide = self._clone_slide(prs, source_prs, clone_idx)

        shapes_content = slide_data.get("shapes", {})
        title = slide_data.get("title")

        # ── Phase 1: Clear ALL text in the cloned slide ───────────────
        # This prevents any original template text from surviving.
        # Formatting (font, size, color, position) is preserved — only
        # <a:t> text nodes are blanked.
        filled_shapes: set[int] = set()  # track shapes we'll fill in Phase 2

        # Clear title placeholder
        for ph in slide.placeholders:
            if ph.placeholder_format.idx == 0:
                if title:
                    self._fill_shape_xml(ph, [title])
                else:
                    self._clear_shape_text_xml(ph)
                filled_shapes.add(id(ph))
                break

        # Build shape map for name-based lookups
        shape_map = self._build_shape_name_map(slide)

        # Mark shapes that will be filled by content
        content_shape_ids: set[int] = set()
        for name in shapes_content:
            shape = shape_map.get(name)
            if shape is not None:
                content_shape_ids.add(id(shape))

        # Clear all other text shapes that won't receive content
        for shape in slide.shapes:
            if id(shape) in filled_shapes or id(shape) in content_shape_ids:
                continue

            # Handle group shapes — clear children that aren't being filled
            # (must check BEFORE has_text_frame since groups don't have text frames)
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                try:
                    for child in shape.shapes:
                        if id(child) in content_shape_ids:
                            continue
                        if child.has_text_frame and len(child.text_frame.text.strip()) > 2:
                            self._clear_shape_text_xml(child)
                except Exception:
                    pass
                continue

            if not shape.has_text_frame:
                continue
            # Skip very small decorative shapes (page numbers, icons, etc.)
            text = shape.text_frame.text.strip()
            if len(text) <= 2:
                continue
            self._clear_shape_text_xml(shape)

        # ── Phase 2: Fill named shapes with new content ───────────────
        if shapes_content:
            for name, lines in shapes_content.items():
                shape = shape_map.get(name)
                if shape is None:
                    logger.debug("Shape '%s' not found in cloned slide", name)
                    continue
                if not shape.has_text_frame:
                    continue
                content = lines if isinstance(lines, list) else [lines]
                self._fill_shape_xml(shape, content)

        if slide_data.get("body"):
            logger.warning(
                "Slide with clone_from=%d also has 'body' — ignored in Clone Mode, use 'shapes' instead",
                clone_idx,
            )

        # Speaker notes
        notes = slide_data.get("notes", "")
        if notes:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = notes

        # Apply design directives (clone mode — no decorative shapes)
        if directives:
            self._apply_design_directives(slide, directives, mode="clone")

    # ── XML-level text editing ─────────────────────────────────────

    @staticmethod
    def _clear_shape_text_xml(shape):
        """Clear all text in a shape while preserving paragraph/run formatting.

        Keeps the first paragraph with an empty first run so that the shape
        retains its font, size, and color settings.  All other paragraphs
        and line breaks are removed.
        """
        if not shape.has_text_frame:
            return
        txBody = shape.text_frame._txBody
        if txBody is None:
            return

        paras = txBody.findall(f'{{{_DML_NS}}}p')
        if not paras:
            return

        # Keep first paragraph, blank its text
        PptxGenerator._set_para_text_xml(paras[0], "")
        # Remove all other paragraphs
        for extra_p in paras[1:]:
            txBody.remove(extra_p)

    @staticmethod
    def _fill_shape_xml(shape, content_lines: list[str]):
        """Replace text in a shape at XML level, preserving all formatting.

        Edits <a:t> text content while keeping:
        - <a:pPr>  paragraph properties (alignment, line spacing, bullets)
        - <a:rPr>  run properties (font, size, bold, color, etc.)
        Excess paragraphs are removed; extra lines clone the first paragraph's
        formatting as a template.
        """
        txBody = shape.text_frame._txBody
        if txBody is None:
            return

        paras = txBody.findall(f'{{{_DML_NS}}}p')
        if not paras or not content_lines:
            return

        # Save first paragraph as a formatting template for extra lines
        template_para = copy.deepcopy(paras[0])

        for i, line in enumerate(content_lines):
            if i < len(paras):
                # Reuse existing paragraph — preserves its specific formatting
                PptxGenerator._set_para_text_xml(paras[i], str(line))
            else:
                # Clone template paragraph structure for additional lines
                new_para = copy.deepcopy(template_para)
                PptxGenerator._set_para_text_xml(new_para, str(line))
                txBody.append(new_para)

        # Remove excess original paragraphs
        for excess in paras[len(content_lines):]:
            txBody.remove(excess)

    @staticmethod
    def _set_para_text_xml(para_elem, text: str):
        """Set text on a <a:p> element, preserving the first run's formatting.

        Keeps <a:pPr> and the first <a:r>'s <a:rPr> unchanged — only the
        <a:t> text is replaced.  Extra runs are removed so no leftover
        original text fragments appear.
        """
        runs = para_elem.findall(f'{{{_DML_NS}}}r')

        if runs:
            # Preserve first run's <a:rPr>, replace its <a:t>
            first_run = runs[0]
            t_elem = first_run.find(f'{{{_DML_NS}}}t')
            if t_elem is None:
                t_elem = etree.SubElement(first_run, f'{{{_DML_NS}}}t')
            t_elem.text = text
            t_elem.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')

            # Remove extra runs (they'd show leftover original text)
            for extra in runs[1:]:
                para_elem.remove(extra)
            # Remove line breaks from old content
            for br in para_elem.findall(f'{{{_DML_NS}}}br'):
                para_elem.remove(br)
        else:
            # No existing runs — create a minimal one
            r = etree.SubElement(para_elem, f'{{{_DML_NS}}}r')
            t = etree.SubElement(r, f'{{{_DML_NS}}}t')
            t.text = text
            t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')

    @staticmethod
    def _build_shape_name_map(slide) -> dict:
        """Build {name: shape} map including GroupShape children.

        GroupShape children are registered under both their plain name
        and the qualified "GroupName/ChildName" form used by style_agent.
        """
        shape_map = {}
        for shape in slide.shapes:
            shape_map[shape.name] = shape
            if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                try:
                    for child in shape.shapes:
                        shape_map[child.name] = child
                        shape_map[f"{shape.name}/{child.name}"] = child
                except Exception:
                    pass
        return shape_map

    # ── Slide building ─────────────────────────────────────────────

    def _add_content_slide(self, prs: Presentation, slide_data: dict, style_profile: dict,
                           directives: dict | None = None):
        """Add a single slide based on AI content data."""
        layout_index = slide_data.get("layout_index", 0)
        # Clamp to valid range
        max_index = len(prs.slide_layouts) - 1
        layout_index = min(layout_index, max_index)
        layout = prs.slide_layouts[layout_index]

        slide = prs.slides.add_slide(layout)

        title_style = style_profile.get("title", {})
        subtitle_style = style_profile.get("subtitle", {})

        # Fill title placeholder
        title = slide_data.get("title", "")
        if title:
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 0:  # Title placeholder
                    self._set_styled_text(ph.text_frame, title, title_style)
                    break

        # Fill subtitle (typically placeholder idx 1)
        subtitle = slide_data.get("subtitle", "")
        if subtitle:
            for ph in slide.placeholders:
                if ph.placeholder_format.idx == 1:
                    self._set_styled_text(ph.text_frame, subtitle, subtitle_style)
                    break

        # Fill body text
        body = slide_data.get("body", [])
        if body:
            self._fill_body(slide, body, style_profile)

        # Add table if present
        table_data = slide_data.get("table")
        if table_data:
            self._add_table_to_slide(slide, table_data, style_profile)

        # Add chart if present
        chart_data = slide_data.get("chart")
        if chart_data:
            self._add_chart_to_slide(prs, slide, chart_data, style_profile)

        # Remove empty placeholders on table/chart slides
        has_visual = bool(table_data) or bool(chart_data)
        if has_visual:
            used_idx = set()
            if title:
                used_idx.add(0)
            if subtitle:
                used_idx.add(1)
            self._remove_empty_placeholders(slide, used_idx=used_idx)

        # Add speaker notes
        notes = slide_data.get("notes", "")
        if notes:
            notes_slide = slide.notes_slide
            notes_slide.notes_text_frame.text = notes

        # Apply design directives (layout mode — includes decorative shapes)
        if directives:
            self._apply_design_directives(slide, directives, mode="layout")

    @staticmethod
    def _remove_empty_placeholders(slide, used_idx: set[int]):
        """Remove placeholders that have no meaningful text content.

        Keeps placeholders whose idx is in *used_idx* (e.g. title).
        """
        spTree = slide.shapes._spTree
        for ph in list(slide.placeholders):
            idx = ph.placeholder_format.idx
            if idx in used_idx:
                continue
            # Check if the placeholder has any visible text
            if ph.has_text_frame:
                text = ph.text_frame.text.strip()
                if not text:
                    spTree.remove(ph._element)

    def _fill_body(self, slide, body: list[str], style_profile: dict):
        """Fill body content into a content placeholder or text box."""
        body_style = style_profile.get("body", {})

        # Find a non-title content placeholder (idx >= 2, or idx 1 if no subtitle was set)
        body_ph = None
        for ph in slide.placeholders:
            idx = ph.placeholder_format.idx
            if idx >= 2 and ph.has_text_frame:
                body_ph = ph
                break
        if body_ph is None:
            # Fallback: use placeholder idx 1 if not already used as subtitle
            for ph in slide.placeholders:
                idx = ph.placeholder_format.idx
                if idx == 1 and ph.has_text_frame:
                    body_ph = ph
                    break

        if body_ph and body_ph.has_text_frame:
            tf = body_ph.text_frame
            tf.clear()
            for i, line in enumerate(body):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                run = para.add_run()
                run.text = line
                self._apply_font_style(run.font, body_style)
        else:
            # No suitable placeholder; add as text box
            txBox = slide.shapes.add_textbox(
                Inches(0.5), Inches(1.8), Inches(9), Inches(5)
            )
            tf = txBox.text_frame
            tf.word_wrap = True
            for i, line in enumerate(body):
                para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
                run = para.add_run()
                run.text = line
                self._apply_font_style(run.font, body_style)

    def _add_chart_to_slide(self, prs: Presentation, slide, chart_config: dict, style_profile: dict):
        """Add a chart to a slide from AI content chart config."""
        chart_type_str = chart_config.get("type", "bar")
        categories = chart_config.get("categories", [])
        series_list = chart_config.get("series", [])
        title = chart_config.get("title", "")

        if not categories or not series_list:
            return

        chart_type_map = {
            "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE,
            "pie": XL_CHART_TYPE.PIE,
        }
        xl_chart_type = chart_type_map.get(chart_type_str, XL_CHART_TYPE.COLUMN_CLUSTERED)

        chart_data = CategoryChartData()
        chart_data.categories = [str(c) for c in categories]

        for s in series_list:
            values = s.get("values", [])
            numeric_values = []
            for v in values:
                try:
                    numeric_values.append(float(v))
                except (ValueError, TypeError):
                    numeric_values.append(0)
            chart_data.add_series(s.get("name", ""), numeric_values)

        chart_frame = slide.shapes.add_chart(
            xl_chart_type,
            Inches(1), Inches(1.5), Inches(8), Inches(5),
            chart_data,
        )
        chart = chart_frame.chart
        if title:
            chart.has_title = True
            chart.chart_title.text_frame.text = title

        # Apply theme accent colors to chart series
        theme_colors = style_profile.get("theme_colors", {})
        accent_keys = [k for k in sorted(theme_colors.keys()) if k.startswith("accent")]
        if accent_keys and hasattr(chart, "series"):
            for i, series in enumerate(chart.series):
                if i < len(accent_keys):
                    color_hex = theme_colors[accent_keys[i]]
                    try:
                        series.format.fill.solid()
                        series.format.fill.fore_color.rgb = RGBColor.from_string(color_hex)
                    except Exception:
                        pass

    def _add_table_to_slide(self, slide, table_config: dict, style_profile: dict):
        """Add a table to a slide from AI content table config."""
        headers = table_config.get("headers", [])
        rows_data = table_config.get("rows", [])

        if not headers or not rows_data:
            return

        header_style = style_profile.get("table_header", {})
        cell_style = style_profile.get("table_cell", {})
        fill_color_hex = header_style.get("fill_color")

        num_rows = len(rows_data) + 1  # +1 for header
        num_cols = len(headers)

        table_shape = slide.shapes.add_table(
            num_rows, num_cols,
            Inches(0.5), Inches(1.5), Inches(9), Inches(0.4 * num_rows),
        )
        table = table_shape.table

        # Header row
        for i, header in enumerate(headers):
            cell = table.cell(0, i)
            self._set_styled_text(cell.text_frame, str(header), header_style)
            # Apply header background fill
            if fill_color_hex:
                self._set_cell_fill(cell, fill_color_hex)

        # Data rows
        for row_idx, row in enumerate(rows_data):
            for col_idx in range(num_cols):
                value = row[col_idx] if col_idx < len(row) else ""
                cell = table.cell(row_idx + 1, col_idx)
                self._set_styled_text(cell.text_frame, str(value), cell_style)

    @staticmethod
    def _set_cell_fill(cell, color_hex: str):
        """Set solid fill color on a table cell."""
        try:
            tcPr = cell._tc.tcPr
            if tcPr is None:
                tcPr = cell._tc._new_tcPr()
                cell._tc.insert(0, tcPr)
            # Remove any existing fill
            for old_fill in tcPr.findall(f'{{{_DML_NS}}}solidFill'):
                tcPr.remove(old_fill)
            solid = etree.SubElement(tcPr, f'{{{_DML_NS}}}solidFill')
            srgb = etree.SubElement(solid, f'{{{_DML_NS}}}srgbClr')
            srgb.set('val', color_hex)
        except Exception as e:
            logger.debug("Could not set cell fill color: %s", e)

    # ── Design directive application ──────────────────────────────

    def _apply_design_directives(self, slide, directives: dict, mode: str):
        """Apply design directives to a slide.

        Args:
            slide: python-pptx slide object
            directives: per-slide directive dict
            mode: "clone" or "layout" (decorative shapes only in layout mode)
        """
        if not directives:
            return

        shape_map = self._build_shape_name_map(slide)

        # Shape enhancements (shadow, gradient)
        for shape_name, enhancements in directives.get("shape_enhancements", {}).items():
            shape = shape_map.get(shape_name)
            if shape is None:
                continue
            if "shadow" in enhancements:
                self._apply_shadow(shape, enhancements["shadow"])
            if "fill_gradient" in enhancements:
                self._apply_gradient_fill(shape, enhancements["fill_gradient"])

        # Decorative shapes (layout mode only)
        if mode == "layout":
            for deco_spec in directives.get("decorative_shapes", []):
                self._add_decorative_shape(slide, deco_spec)

        # Table enhancements
        table_enh = directives.get("table_enhancements")
        if table_enh:
            for shape in slide.shapes:
                if shape.has_table:
                    self._apply_table_enhancement(shape, table_enh)

        # Text highlights
        for shape_name, hl_spec in directives.get("text_highlights", {}).items():
            if shape_name == "__body__":
                # Find body placeholder
                for ph in slide.placeholders:
                    if ph.placeholder_format.idx >= 2 and ph.has_text_frame:
                        self._apply_text_highlight_patterns(ph, hl_spec.get("patterns", []))
                        break
            else:
                shape = shape_map.get(shape_name)
                if shape is not None and shape.has_text_frame:
                    self._apply_text_highlight_patterns(shape, hl_spec.get("patterns", []))

    @staticmethod
    def _apply_shadow(shape, params: dict):
        """Add drop shadow (<a:outerShdw>) to a shape's effect list."""
        try:
            spPr = shape._element.find(f'{{{_DML_NS}}}spPr')
            if spPr is None:
                spPr = shape._element.find(f'.//{{{_DML_NS}}}spPr')
            if spPr is None:
                return

            # Find or create effectLst
            effectLst = spPr.find(f'{{{_DML_NS}}}effectLst')
            if effectLst is None:
                effectLst = etree.SubElement(spPr, f'{{{_DML_NS}}}effectLst')

            # Remove existing outer shadow if any
            for old in effectLst.findall(f'{{{_DML_NS}}}outerShdw'):
                effectLst.remove(old)

            # Create outer shadow
            outerShdw = etree.SubElement(effectLst, f'{{{_DML_NS}}}outerShdw')
            outerShdw.set('blurRad', str(params.get("blur", 40000)))
            outerShdw.set('dist', str(params.get("dist", 20000)))
            outerShdw.set('dir', str(params.get("dir", 2700000)))
            outerShdw.set('algn', 'tl')
            outerShdw.set('rotWithShape', '0')

            srgbClr = etree.SubElement(outerShdw, f'{{{_DML_NS}}}srgbClr')
            srgbClr.set('val', params.get("color", "000000"))

            alpha = etree.SubElement(srgbClr, f'{{{_DML_NS}}}alpha')
            alpha_pct = params.get("alpha", 40) * 1000  # convert to 1000ths of percent
            alpha.set('val', str(alpha_pct))

        except Exception as e:
            logger.debug("Could not apply shadow to '%s': %s", getattr(shape, 'name', '?'), e)

    @staticmethod
    def _apply_gradient_fill(shape, params: dict):
        """Apply gradient fill (<a:gradFill>) to a shape."""
        try:
            spPr = shape._element.find(f'{{{_DML_NS}}}spPr')
            if spPr is None:
                spPr = shape._element.find(f'.//{{{_DML_NS}}}spPr')
            if spPr is None:
                return

            # Remove existing fills
            for tag in ('solidFill', 'gradFill', 'noFill', 'pattFill'):
                for old in spPr.findall(f'{{{_DML_NS}}}{tag}'):
                    spPr.remove(old)

            gradFill = etree.SubElement(spPr, f'{{{_DML_NS}}}gradFill')
            gsLst = etree.SubElement(gradFill, f'{{{_DML_NS}}}gsLst')

            for stop in params.get("stops", []):
                gs = etree.SubElement(gsLst, f'{{{_DML_NS}}}gs')
                gs.set('pos', str(stop["pos"]))
                srgbClr = etree.SubElement(gs, f'{{{_DML_NS}}}srgbClr')
                srgbClr.set('val', stop["color"])

            lin = etree.SubElement(gradFill, f'{{{_DML_NS}}}lin')
            lin.set('ang', str(params.get("angle", 5400000)))
            lin.set('scaled', '1')

        except Exception as e:
            logger.debug("Could not apply gradient fill to '%s': %s", getattr(shape, 'name', '?'), e)

    @staticmethod
    def _add_decorative_shape(slide, deco_spec: dict):
        """Add a decorative shape (accent bar, divider) to the slide."""
        try:
            shape_type = deco_spec.get("type", "accent_bar")
            left = deco_spec.get("left", 457200)
            top = deco_spec.get("top", 1371600)
            width = deco_spec.get("width", 3600000)
            height = deco_spec.get("height", 36000)
            fill_color = deco_spec.get("fill_color", "2E86AB")

            shape = slide.shapes.add_shape(
                MSO_SHAPE.RECTANGLE,
                Emu(left), Emu(top), Emu(width), Emu(height),
            )
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string(fill_color)

            # Remove outline for a clean look
            shape.line.fill.background()

        except Exception as e:
            logger.debug("Could not add decorative shape: %s", e)

    @staticmethod
    def _apply_text_highlight_patterns(shape, patterns: list[dict]):
        """Highlight matching text patterns within a shape by splitting runs.

        For each pattern, finds matching text in runs and applies color/bold
        to the matched portion by splitting the run into before/match/after.
        """
        if not patterns or not shape.has_text_frame:
            return

        try:
            txBody = shape.text_frame._txBody
            if txBody is None:
                return

            for pattern_spec in patterns:
                match_text = pattern_spec.get("match", "")
                color_hex = pattern_spec.get("color", "2E86AB")
                bold = pattern_spec.get("bold", True)
                if not match_text:
                    continue

                # Iterate all paragraphs and runs
                for para in txBody.findall(f'{{{_DML_NS}}}p'):
                    runs = para.findall(f'{{{_DML_NS}}}r')
                    for run in list(runs):
                        t_elem = run.find(f'{{{_DML_NS}}}t')
                        if t_elem is None or t_elem.text is None:
                            continue

                        text = t_elem.text
                        idx = text.find(match_text)
                        if idx == -1:
                            continue

                        # Get existing run properties for cloning
                        rPr = run.find(f'{{{_DML_NS}}}rPr')
                        rPr_template = copy.deepcopy(rPr) if rPr is not None else None

                        # Split into: before | match | after
                        before = text[:idx]
                        matched = text[idx:idx + len(match_text)]
                        after = text[idx + len(match_text):]

                        run_parent_idx = list(para).index(run)

                        # Update current run to "before" text
                        if before:
                            t_elem.text = before
                            t_elem.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                            insert_pos = run_parent_idx + 1
                        else:
                            para.remove(run)
                            insert_pos = run_parent_idx

                        # Create highlighted run for matched text
                        highlight_run = etree.Element(f'{{{_DML_NS}}}r')
                        h_rPr = copy.deepcopy(rPr_template) if rPr_template is not None else etree.SubElement(highlight_run, f'{{{_DML_NS}}}rPr')
                        if h_rPr.getparent() is None:
                            highlight_run.insert(0, h_rPr)
                        h_rPr.set('b', '1' if bold else '0')

                        # Set highlight color
                        for old_fill in h_rPr.findall(f'{{{_DML_NS}}}solidFill'):
                            h_rPr.remove(old_fill)
                        solidFill = etree.SubElement(h_rPr, f'{{{_DML_NS}}}solidFill')
                        srgbClr = etree.SubElement(solidFill, f'{{{_DML_NS}}}srgbClr')
                        srgbClr.set('val', color_hex)

                        h_t = etree.SubElement(highlight_run, f'{{{_DML_NS}}}t')
                        h_t.text = matched
                        h_t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                        para.insert(insert_pos, highlight_run)

                        # Create run for "after" text
                        if after:
                            after_run = etree.Element(f'{{{_DML_NS}}}r')
                            if rPr_template is not None:
                                after_run.insert(0, copy.deepcopy(rPr_template))
                            a_t = etree.SubElement(after_run, f'{{{_DML_NS}}}t')
                            a_t.text = after
                            a_t.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                            para.insert(insert_pos + 1, after_run)

        except Exception as e:
            logger.debug("Could not apply text highlights to '%s': %s", getattr(shape, 'name', '?'), e)

    def _apply_table_enhancement(self, table_shape, params: dict):
        """Apply alternating row colors and header gradient to a table."""
        try:
            table = table_shape.table
            num_rows = len(table.rows)
            num_cols = len(table.columns)

            # Alternating row colors
            alt_color = params.get("alt_row_color")
            if alt_color:
                for row_idx in range(1, num_rows):  # skip header
                    if row_idx % 2 == 0:  # even rows (0-indexed, so 2nd data row)
                        for col_idx in range(num_cols):
                            cell = table.cell(row_idx, col_idx)
                            self._set_cell_fill(cell, alt_color)

            # Header gradient
            header_gradient = params.get("header_gradient")
            if header_gradient and num_rows > 0:
                for col_idx in range(num_cols):
                    cell = table.cell(0, col_idx)
                    self._set_cell_gradient(cell, header_gradient)

        except Exception as e:
            logger.debug("Could not apply table enhancement: %s", e)

    @staticmethod
    def _set_cell_gradient(cell, gradient_stops: list[dict]):
        """Set gradient fill on a table cell."""
        try:
            tcPr = cell._tc.tcPr
            if tcPr is None:
                tcPr = cell._tc._new_tcPr()
                cell._tc.insert(0, tcPr)

            # Remove existing fills
            for tag in ('solidFill', 'gradFill', 'noFill'):
                for old in tcPr.findall(f'{{{_DML_NS}}}{tag}'):
                    tcPr.remove(old)

            gradFill = etree.SubElement(tcPr, f'{{{_DML_NS}}}gradFill')
            gsLst = etree.SubElement(gradFill, f'{{{_DML_NS}}}gsLst')

            for stop in gradient_stops:
                gs = etree.SubElement(gsLst, f'{{{_DML_NS}}}gs')
                gs.set('pos', str(stop["pos"]))
                srgbClr = etree.SubElement(gs, f'{{{_DML_NS}}}srgbClr')
                srgbClr.set('val', stop["color"])

            lin = etree.SubElement(gradFill, f'{{{_DML_NS}}}lin')
            lin.set('ang', '0')  # left-to-right for headers
            lin.set('scaled', '1')

        except Exception as e:
            logger.debug("Could not set cell gradient: %s", e)
