"""PowerPoint generator - Hybrid approach.

Mode A: Template placeholders - preserves master slide design, replaces {{variable}} in text.
Mode B: Dynamic slides - generates charts/tables using python-pptx API.

Inspired by claude-office-skills inventory/replace workflow.
"""
import copy
import json
import re
from typing import Any

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt, Emu

from app.services.generators.base import BaseGenerator

PLACEHOLDER_RE = re.compile(r"\{\{\s*(\w[\w.]*)\s*\}\}")


class PptxGenerator(BaseGenerator):
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        prs = Presentation(template_path)
        slide_config = data.get("_slide_config", [])

        # Step 1: Replace placeholders in all existing slides (Mode A)
        self._replace_placeholders(prs, data)

        # Step 2: Process dynamic slides if configured (Mode B)
        for config in slide_config:
            slide_type = config.get("type", "static")
            if slide_type == "dynamic_chart":
                self._add_chart_slide(prs, config, data)
            elif slide_type == "dynamic_table":
                self._add_table_slide(prs, config, data)

        prs.save(output_path)
        return output_path

    def _replace_placeholders(self, prs: Presentation, data: dict):
        """Replace {{variable}} placeholders in all slides, preserving formatting."""
        for slide in prs.slides:
            for shape in slide.shapes:
                if shape.has_text_frame:
                    self._replace_in_text_frame(shape.text_frame, data)
                if shape.has_table:
                    for row in shape.table.rows:
                        for cell in row.cells:
                            self._replace_in_text_frame(cell.text_frame, data)

    def _replace_in_text_frame(self, text_frame, data: dict):
        """Replace placeholders while preserving run-level formatting."""
        for paragraph in text_frame.paragraphs:
            # Combine all runs to find placeholders that may span multiple runs
            full_text = "".join(run.text for run in paragraph.runs)
            matches = list(PLACEHOLDER_RE.finditer(full_text))
            if not matches:
                continue

            # Build replacement text
            new_text = full_text
            for match in reversed(matches):
                key = match.group(1)
                value = self._resolve_value(key, data)
                new_text = new_text[:match.start()] + str(value) + new_text[match.end():]

            # Apply to first run, clear the rest (preserves first run's formatting)
            if paragraph.runs:
                paragraph.runs[0].text = new_text
                for run in paragraph.runs[1:]:
                    run.text = ""

    def _resolve_value(self, key: str, data: dict) -> Any:
        """Resolve dotted key like 'data.sales.total' from nested dict."""
        parts = key.split(".")
        value = data
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part, f"{{{{{key}}}}}")
            else:
                return f"{{{{{key}}}}}"
        return value

    def _add_chart_slide(self, prs: Presentation, config: dict, data: dict):
        """Add a chart slide using python-pptx."""
        data_key = config.get("data_key", "")
        chart_data_raw = data.get(data_key, [])
        if not chart_data_raw:
            return

        chart_type_str = config.get("chart_type", "bar")
        x_axis = config.get("x_axis", "")
        y_axis = config.get("y_axis", "")
        title = config.get("title", "")

        chart_type_map = {
            "bar": XL_CHART_TYPE.COLUMN_CLUSTERED,
            "line": XL_CHART_TYPE.LINE,
            "pie": XL_CHART_TYPE.PIE,
        }
        xl_chart_type = chart_type_map.get(chart_type_str, XL_CHART_TYPE.COLUMN_CLUSTERED)

        # Use blank layout or first available
        layout = prs.slide_layouts[-1]  # Usually blank
        slide = prs.slides.add_slide(layout)

        chart_data = CategoryChartData()
        categories = [str(item.get(x_axis, "")) for item in chart_data_raw]
        chart_data.categories = categories

        # Support multiple y-axis columns
        y_cols = [y_axis] if isinstance(y_axis, str) else y_axis
        for col in y_cols:
            values = [item.get(col, 0) for item in chart_data_raw]
            chart_data.add_series(col, values)

        chart = slide.shapes.add_chart(
            xl_chart_type,
            Inches(1), Inches(1.5), Inches(8), Inches(5),
            chart_data,
        ).chart
        if title:
            chart.has_title = True
            chart.chart_title.text_frame.text = title

    def _add_table_slide(self, prs: Presentation, config: dict, data: dict):
        """Add a table slide using python-pptx."""
        data_key = config.get("data_key", "")
        table_data = data.get(data_key, [])
        columns = config.get("columns", [])
        title = config.get("title", "")

        if not table_data or not columns:
            return

        layout = prs.slide_layouts[-1]
        slide = prs.slides.add_slide(layout)

        rows = len(table_data) + 1  # +1 for header
        cols = len(columns)

        table_shape = slide.shapes.add_table(
            rows, cols,
            Inches(0.5), Inches(1.5), Inches(9), Inches(0.4 * rows),
        )
        table = table_shape.table

        # Header row
        for i, col_name in enumerate(columns):
            cell = table.cell(0, i)
            cell.text = str(col_name)

        # Data rows
        for row_idx, item in enumerate(table_data):
            for col_idx, col_name in enumerate(columns):
                cell = table.cell(row_idx + 1, col_idx)
                cell.text = str(item.get(col_name, ""))
