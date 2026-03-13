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
    def test_replace_placeholders(self, tmp_path, sample_data):
        from app.services.generators.pptx_gen import PptxGenerator

        # Create template
        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        slide_layout = prs.slide_layouts[0]
        slide = prs.slides.add_slide(slide_layout)
        slide.shapes.title.text = "{{report_title}}"
        slide.placeholders[1].text = "{{date}} | {{author}}"
        prs.save(str(template_path))

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), sample_data, output_path)

        assert Path(result).exists()
        output_prs = Presentation(result)
        slide = output_prs.slides[0]
        assert "2024년 3분기 영업 보고서" in slide.shapes.title.text

    def test_dynamic_chart(self, tmp_path):
        from app.services.generators.pptx_gen import PptxGenerator

        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(str(template_path))

        data = {
            "monthly_sales": [
                {"month": "1월", "revenue": 100},
                {"month": "2월", "revenue": 120},
                {"month": "3월", "revenue": 150},
            ],
            "_slide_config": [{
                "type": "dynamic_chart",
                "chart_type": "bar",
                "data_key": "monthly_sales",
                "x_axis": "month",
                "y_axis": "revenue",
                "title": "월별 매출",
            }],
        }

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), data, output_path)

        assert Path(result).exists()
        output_prs = Presentation(result)
        # Original slide + chart slide
        assert len(output_prs.slides) == 2

    def test_dynamic_table(self, tmp_path):
        from app.services.generators.pptx_gen import PptxGenerator

        template_path = tmp_path / "template.pptx"
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[6])
        prs.save(str(template_path))

        data = {
            "department_kpi": [
                {"부서": "영업1팀", "목표": "50억", "실적": "53억"},
                {"부서": "영업2팀", "목표": "45억", "실적": "47억"},
            ],
            "_slide_config": [{
                "type": "dynamic_table",
                "data_key": "department_kpi",
                "columns": ["부서", "목표", "실적"],
            }],
        }

        output_path = str(tmp_path / "output.pptx")
        gen = PptxGenerator()
        result = gen.generate(str(template_path), data, output_path)

        assert Path(result).exists()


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
