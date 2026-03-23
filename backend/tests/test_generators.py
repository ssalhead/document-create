"""Tests for document generators."""
import pytest
from pathlib import Path

from docx import Document
from pptx import Presentation
from openpyxl import load_workbook, Workbook
from docxtpl import DocxTemplate


class TestDocxGenerator:
    def test_generate_from_template(self, tmp_path, sample_data):
        from app.services.generators.docx_gen import DocxGenerator

        # Create a simple template
        template_path = tmp_path / "template.docx"
        doc = Document()
        doc.add_paragraph("{{ report_title }}")
        doc.add_paragraph("작성일: {{ date }}")
        doc.add_paragraph("{{ summary }}")
        doc.save(str(template_path))

        # Make it a docxtpl template
        tpl = DocxTemplate(str(template_path))
        tpl.render(sample_data)
        tpl.save(str(template_path))

        # Re-create fresh template for actual test
        doc2 = Document()
        doc2.add_paragraph("{{ report_title }}")
        doc2.add_paragraph("작성일: {{ date }}")
        doc2.add_paragraph("{{ summary }}")
        doc2.save(str(template_path))

        output_path = str(tmp_path / "output.docx")
        gen = DocxGenerator()
        result = gen.generate(str(template_path), sample_data, output_path)

        assert Path(result).exists()
        output_doc = Document(result)
        full_text = "\n".join(p.text for p in output_doc.paragraphs)
        assert "2024년 3분기 영업 보고서" in full_text
        assert "2024-09-30" in full_text


class TestPptxGenerator:
    def test_slide_with_title_and_body(self, tmp_path):
        from app.services.generators.pptx_gen import PptxGenerator

        # Create template with a title slide layout
        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[0])
        prs.save(str(template_path))

        data = {
            "report_name": "2024년 3분기 영업 보고서",
            "style_profile": {
                "title": {"font_name": "맑은 고딕", "font_size": 266700, "bold": True, "color": "26247B"},
                "subtitle": {"font_name": "맑은 고딕", "font_size": 177800},
                "body": {"font_name": "맑은 고딕", "font_size": 165100},
                "table_header": {"font_name": "맑은 고딕", "font_size": 140000, "color": "FFFFFF", "bold": True, "fill_color": "26247B"},
                "table_cell": {"font_name": "맑은 고딕", "font_size": 127000},
                "theme_colors": {},
            },
            "slides": [
                {
                    "layout_index": 0,
                    "title": "Original Title",
                    "subtitle": "부제목",
                },
            ],
        }

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), data, output_path)

        assert Path(result).exists()
        output_prs = Presentation(result)
        assert len(output_prs.slides) == 1
        slide = output_prs.slides[0]
        # First slide title should be overridden with report_name
        assert slide.shapes.title.text == "2024년 3분기 영업 보고서"

    def test_chart_slide(self, tmp_path):
        from app.services.generators.pptx_gen import PptxGenerator

        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(str(template_path))

        data = {
            "style_profile": {
                "title": {}, "subtitle": {}, "body": {},
                "table_header": {}, "table_cell": {},
                "theme_colors": {"accent1": "4472C4", "accent2": "ED7D31"},
            },
            "slides": [
                {
                    "layout_index": 6,
                    "title": "월별 매출",
                    "chart": {
                        "type": "bar",
                        "categories": ["1월", "2월", "3월"],
                        "series": [{"name": "매출", "values": [100, 120, 150]}],
                        "title": "월별 매출",
                    },
                },
            ],
        }

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), data, output_path)

        assert Path(result).exists()
        output_prs = Presentation(result)
        assert len(output_prs.slides) == 1

    def test_table_slide(self, tmp_path):
        from app.services.generators.pptx_gen import PptxGenerator

        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(str(template_path))

        data = {
            "style_profile": {
                "title": {}, "subtitle": {}, "body": {},
                "table_header": {"font_name": "맑은 고딕", "bold": True, "color": "FFFFFF", "fill_color": "26247B"},
                "table_cell": {"font_name": "맑은 고딕"},
                "theme_colors": {},
            },
            "slides": [
                {
                    "layout_index": 6,
                    "title": "KPI 현황",
                    "table": {
                        "headers": ["부서", "목표", "실적"],
                        "rows": [
                            ["영업1팀", "50억", "53억"],
                            ["영업2팀", "45억", "47억"],
                        ],
                    },
                },
            ],
        }

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), data, output_path)

        assert Path(result).exists()
        output_prs = Presentation(result)
        assert len(output_prs.slides) == 1


class TestXlsxGenerator:
    def test_replace_placeholders(self, tmp_path, sample_data):
        from app.services.generators.xlsx_gen import XlsxGenerator

        template_path = tmp_path / "template.xlsx"
        wb = Workbook()
        ws = wb.active
        ws["A1"] = "{{report_title}}"
        ws["A2"] = "작성일: {{date}}"
        ws["A3"] = "{{summary}}"
        wb.save(str(template_path))

        output_path = str(tmp_path / "output.xlsx")
        gen = XlsxGenerator()
        result = gen.generate(str(template_path), sample_data, output_path)

        assert Path(result).exists()
        output_wb = load_workbook(result)
        ws = output_wb.active
        assert ws["A1"].value == "2024년 3분기 영업 보고서"
        assert "2024-09-30" in str(ws["A2"].value)


class TestPdfGenerator:
    def test_generate_from_html_template(self, tmp_path, sample_data):
        from app.services.generators.pdf_gen import PdfGenerator

        template_path = tmp_path / "template.html"
        template_path.write_text("""<!DOCTYPE html>
<html><body>
<h1>{{ title }}</h1>
<p>{{ summary }}</p>
</body></html>""", encoding="utf-8")

        data = {"title": sample_data["report_title"], "summary": sample_data["summary"]}
        output_path = str(tmp_path / "output.pdf")

        gen = PdfGenerator()
        result = gen.generate(str(template_path), data, output_path)
        assert Path(result).exists()
        assert Path(result).stat().st_size > 0

    def test_generate_default_html(self, tmp_path, sample_data):
        from app.services.generators.pdf_gen import PdfGenerator

        # Use a non-HTML template to trigger default HTML generation
        template_path = tmp_path / "template.txt"
        template_path.write_text("placeholder")

        data = {
            "title": sample_data["report_title"],
            "summary": sample_data["summary"],
            "sections": sample_data["sections"],
            "tables": sample_data["tables"],
        }

        output_path = str(tmp_path / "output.pdf")
        gen = PdfGenerator()
        result = gen.generate(str(template_path), data, output_path)
        assert Path(result).exists()
