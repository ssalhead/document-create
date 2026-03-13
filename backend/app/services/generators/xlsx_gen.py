"""Excel generator using openpyxl - preserves cell formatting while replacing {{variable}} placeholders."""
import copy
import re
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from app.services.generators.base import BaseGenerator

PLACEHOLDER_RE = re.compile(r"\{\{\s*(\w[\w.]*)\s*\}\}")
LOOP_START_RE = re.compile(r"\{%\s*for\s+(\w+)\s+in\s+(\w[\w.]*)\s*%\}")
LOOP_END_RE = re.compile(r"\{%\s*endfor\s*%\}")


class XlsxGenerator(BaseGenerator):
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        wb = load_workbook(template_path)

        for ws in wb.worksheets:
            self._process_sheet(ws, data)

        wb.save(output_path)
        return output_path

    def _process_sheet(self, ws, data: dict):
        """Process a worksheet: handle loops first, then simple replacements."""
        # First pass: find and expand loop rows
        self._expand_loops(ws, data)
        # Second pass: replace simple placeholders
        self._replace_placeholders(ws, data)

    def _expand_loops(self, ws, data: dict):
        """Find {%for item in collection%} ... {%endfor%} patterns and expand rows."""
        row_idx = 1
        while row_idx <= ws.max_row:
            cell_value = str(ws.cell(row=row_idx, column=1).value or "")
            loop_match = LOOP_START_RE.search(cell_value)

            if loop_match:
                item_var = loop_match.group(1)
                collection_key = loop_match.group(2)
                collection = self._resolve_value(collection_key, data)

                if not isinstance(collection, list):
                    row_idx += 1
                    continue

                # Find endfor row
                endfor_row = None
                for r in range(row_idx + 1, ws.max_row + 1):
                    val = str(ws.cell(row=r, column=1).value or "")
                    if LOOP_END_RE.search(val):
                        endfor_row = r
                        break

                if endfor_row is None:
                    row_idx += 1
                    continue

                # Template rows between for/endfor
                template_rows = list(range(row_idx + 1, endfor_row))
                num_template_rows = len(template_rows)
                num_items = len(collection)

                # Delete the for/endfor marker rows, expand template
                # Clear the for marker
                ws.cell(row=row_idx, column=1).value = ""

                # For each item, duplicate the template rows
                insert_row = row_idx + 1
                for item_idx, item in enumerate(collection):
                    for tmpl_offset, tmpl_row in enumerate(template_rows):
                        target_row = insert_row + item_idx * num_template_rows + tmpl_offset
                        if item_idx > 0:
                            # Insert new row by shifting
                            ws.insert_rows(target_row)
                        for col in range(1, ws.max_column + 1):
                            src_cell = ws.cell(row=tmpl_row + item_idx * num_template_rows, column=col)
                            dest_cell = ws.cell(row=target_row, column=col)
                            if item_idx > 0:
                                # Copy from original template
                                orig_cell = ws.cell(row=template_rows[tmpl_offset], column=col)
                                dest_cell.value = orig_cell.value
                            # Replace item references
                            if dest_cell.value and isinstance(dest_cell.value, str):
                                dest_cell.value = dest_cell.value.replace(
                                    f"{{{{{item_var}.", "{{"
                                )
                                # Now resolve with item data
                                for match in PLACEHOLDER_RE.finditer(str(dest_cell.value)):
                                    key = match.group(1)
                                    if isinstance(item, dict):
                                        val = item.get(key, "")
                                    else:
                                        val = str(item)
                                    dest_cell.value = str(dest_cell.value).replace(
                                        match.group(0), str(val)
                                    )

                row_idx = insert_row + num_items * num_template_rows
            else:
                row_idx += 1

    def _replace_placeholders(self, ws, data: dict):
        """Replace {{variable}} in all cells, preserving cell formatting."""
        for row in ws.iter_rows():
            for cell in row:
                if cell.value and isinstance(cell.value, str):
                    matches = list(PLACEHOLDER_RE.finditer(cell.value))
                    if not matches:
                        continue
                    new_value = cell.value
                    for match in reversed(matches):
                        key = match.group(1)
                        value = self._resolve_value(key, data)
                        new_value = new_value[:match.start()] + str(value) + new_value[match.end():]

                    # Try to preserve numeric types
                    if len(matches) == 1 and matches[0].group(0) == cell.value.strip():
                        resolved = self._resolve_value(matches[0].group(1), data)
                        if isinstance(resolved, (int, float)):
                            cell.value = resolved
                            continue
                    cell.value = new_value

    def _resolve_value(self, key: str, data: dict) -> Any:
        parts = key.split(".")
        value = data
        for part in parts:
            if isinstance(value, dict):
                value = value.get(part, f"{{{{{key}}}}}")
            elif isinstance(value, list) and part.isdigit():
                idx = int(part)
                value = value[idx] if idx < len(value) else f"{{{{{key}}}}}"
            else:
                return f"{{{{{key}}}}}"
        return value
