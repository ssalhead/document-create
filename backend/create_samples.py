"""Create sample template files for testing."""
from pathlib import Path

from docxtpl import DocxTemplate
from docx import Document
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.enum.text import PP_ALIGN
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

TEMPLATE_DIR = Path(__file__).parent / "templates"
TEMPLATE_DIR.mkdir(exist_ok=True)


def create_docx_template():
    """Create a sample Word report template with Jinja2 placeholders."""
    doc = Document()

    # Title
    title = doc.add_heading(level=0)
    run = title.add_run("{{ report_title }}")
    run.font.size = Pt(28)

    # Subtitle/Date
    p = doc.add_paragraph()
    p.add_run("작성일: {{ date }}").font.size = Pt(12)

    doc.add_paragraph()  # spacer

    # Summary section
    doc.add_heading("1. 요약", level=1)
    doc.add_paragraph("{{ summary }}")

    # Data table with loop
    doc.add_heading("2. 상세 데이터", level=1)
    doc.add_paragraph("아래 표는 데이터 소스에서 조회된 결과입니다.")

    # Note: docxtpl supports table loops with {% for %} in the actual .docx file
    # For programmatic creation, we add a placeholder table
    table = doc.add_table(rows=2, cols=4)
    table.style = "Table Grid"
    headers = ["항목", "목표", "실적", "달성률"]
    for i, header in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = header
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.font.bold = True

    # Template row (will be replaced by loop data)
    template_row = table.rows[1]
    template_row.cells[0].text = "{{ item_name }}"
    template_row.cells[1].text = "{{ item_target }}"
    template_row.cells[2].text = "{{ item_actual }}"
    template_row.cells[3].text = "{{ item_rate }}"

    # Conclusion
    doc.add_heading("3. 결론", level=1)
    doc.add_paragraph("{{ conclusion }}")

    # Footer
    doc.add_paragraph()
    p = doc.add_paragraph()
    p.add_run("{{ author }} | {{ department }}").font.size = Pt(10)

    output_path = TEMPLATE_DIR / "sample_report.docx"
    doc.save(str(output_path))
    print(f"Created: {output_path}")


def create_pptx_template():
    """Create a sample PPT template with placeholders."""
    prs = Presentation()
    prs.slide_width = Inches(13.33)
    prs.slide_height = Inches(7.5)

    # Slide 1: Title slide
    slide_layout = prs.slide_layouts[0]
    slide = prs.slides.add_slide(slide_layout)
    title = slide.shapes.title
    title.text = "{{report_title}}"
    subtitle = slide.placeholders[1]
    subtitle.text = "{{date}} | {{author}}"

    # Slide 2: Content slide
    slide_layout = prs.slide_layouts[1]
    slide = prs.slides.add_slide(slide_layout)
    title = slide.shapes.title
    title.text = "{{section_title}}"
    body = slide.placeholders[1]
    body.text = "{{section_content}}"

    # Slide 3: Blank slide (for dynamic chart/table)
    slide_layout = prs.slide_layouts[6]  # blank
    slide = prs.slides.add_slide(slide_layout)
    txBox = slide.shapes.add_textbox(Inches(1), Inches(0.5), Inches(8), Inches(1))
    tf = txBox.text_frame
    tf.text = "{{chart_title}}"

    output_path = TEMPLATE_DIR / "sample_presentation.pptx"
    prs.save(str(output_path))
    print(f"Created: {output_path}")


def create_xlsx_template():
    """Create a sample Excel template with placeholders."""
    wb = Workbook()
    ws = wb.active
    ws.title = "보고서"

    # Styles
    header_font = Font(name="맑은 고딕", size=16, bold=True, color="1A365D")
    sub_font = Font(name="맑은 고딕", size=11, color="666666")
    table_header_font = Font(name="맑은 고딕", size=11, bold=True, color="FFFFFF")
    table_header_fill = PatternFill(start_color="2B6CB0", end_color="2B6CB0", fill_type="solid")
    border = Border(
        bottom=Side(style="thin", color="E2E8F0"),
    )

    # Title
    ws["A1"] = "{{report_title}}"
    ws["A1"].font = header_font
    ws.merge_cells("A1:F1")

    # Date & Author
    ws["A2"] = "작성일: {{date}}"
    ws["A2"].font = sub_font
    ws["D2"] = "작성자: {{author}}"
    ws["D2"].font = sub_font

    # Summary
    ws["A4"] = "요약"
    ws["A4"].font = Font(name="맑은 고딕", size=13, bold=True)
    ws["A5"] = "{{summary}}"

    # Data table headers (row 7)
    headers = ["부서", "항목", "목표", "실적", "달성률", "비고"]
    for i, header in enumerate(headers):
        cell = ws.cell(row=7, column=i + 1)
        cell.value = header
        cell.font = table_header_font
        cell.fill = table_header_fill
        cell.alignment = Alignment(horizontal="center")

    # Template data rows (will be replaced)
    for row_num in range(8, 13):
        ws.cell(row=row_num, column=1).value = f"{{{{dept_{row_num - 7}}}}}"
        ws.cell(row=row_num, column=2).value = f"{{{{item_{row_num - 7}}}}}"
        ws.cell(row=row_num, column=3).value = f"{{{{target_{row_num - 7}}}}}"
        ws.cell(row=row_num, column=4).value = f"{{{{actual_{row_num - 7}}}}}"
        ws.cell(row=row_num, column=5).value = f"{{{{rate_{row_num - 7}}}}}"
        ws.cell(row=row_num, column=6).value = f"{{{{note_{row_num - 7}}}}}"
        for col in range(1, 7):
            ws.cell(row=row_num, column=col).border = border

    # Column widths
    ws.column_dimensions["A"].width = 15
    ws.column_dimensions["B"].width = 20
    ws.column_dimensions["C"].width = 15
    ws.column_dimensions["D"].width = 15
    ws.column_dimensions["E"].width = 12
    ws.column_dimensions["F"].width = 20

    output_path = TEMPLATE_DIR / "sample_spreadsheet.xlsx"
    wb.save(str(output_path))
    print(f"Created: {output_path}")


def create_pdf_template():
    """Create a sample HTML template for PDF generation."""
    html = """<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        @page {
            size: A4;
            margin: 2cm;
            @bottom-center {
                content: "Page " counter(page) " of " counter(pages);
                font-size: 9px;
                color: #999;
            }
        }
        body {
            font-family: 'Noto Sans KR', 'Malgun Gothic', sans-serif;
            color: #333;
            line-height: 1.6;
            font-size: 11pt;
        }
        .header {
            background: linear-gradient(135deg, #1a365d, #2b6cb0);
            color: white;
            padding: 30px;
            margin: -2cm -2cm 30px -2cm;
        }
        .header h1 { margin: 0; font-size: 24pt; }
        .header .meta { opacity: 0.8; margin-top: 10px; }
        h2 {
            color: #2b6cb0;
            border-left: 4px solid #2b6cb0;
            padding-left: 12px;
            margin-top: 30px;
        }
        .summary-box {
            background: #ebf8ff;
            border-radius: 8px;
            padding: 20px;
            margin: 20px 0;
        }
        table {
            width: 100%;
            border-collapse: collapse;
            margin: 15px 0;
        }
        th {
            background: #2b6cb0;
            color: white;
            padding: 10px 12px;
            text-align: left;
            font-weight: 600;
        }
        td {
            padding: 8px 12px;
            border-bottom: 1px solid #e2e8f0;
        }
        tr:nth-child(even) { background: #f7fafc; }
        .footer {
            margin-top: 40px;
            padding-top: 20px;
            border-top: 1px solid #e2e8f0;
            color: #999;
            font-size: 9pt;
        }
    </style>
</head>
<body>
    <div class="header">
        <h1>{{ title }}</h1>
        <div class="meta">{{ date }} | {{ author }} | {{ department }}</div>
    </div>

    <div class="summary-box">
        <strong>요약:</strong> {{ summary }}
    </div>

    {% for section in sections %}
    <h2>{{ section.title }}</h2>
    <p>{{ section.content }}</p>
    {% endfor %}

    {% if tables %}
    {% for table_name, table_rows in tables.items() %}
    <h2>{{ table_name }}</h2>
    {% if table_rows %}
    <table>
        <thead>
            <tr>
            {% for col in table_rows[0].keys() %}
                <th>{{ col }}</th>
            {% endfor %}
            </tr>
        </thead>
        <tbody>
        {% for row in table_rows %}
            <tr>
            {% for val in row.values() %}
                <td>{{ val }}</td>
            {% endfor %}
            </tr>
        {% endfor %}
        </tbody>
    </table>
    {% endif %}
    {% endfor %}
    {% endif %}

    <div class="footer">
        본 보고서는 자동 생성 시스템에 의해 작성되었습니다.
    </div>
</body>
</html>"""

    output_path = TEMPLATE_DIR / "sample_report.html"
    output_path.write_text(html, encoding="utf-8")
    print(f"Created: {output_path}")


if __name__ == "__main__":
    create_docx_template()
    create_pptx_template()
    create_xlsx_template()
    create_pdf_template()
    print("All sample templates created successfully!")
