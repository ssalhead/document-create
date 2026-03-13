"""PDF generator using WeasyPrint + Jinja2 HTML templates."""
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, BaseLoader
from weasyprint import HTML

from app.services.generators.base import BaseGenerator


class PdfGenerator(BaseGenerator):
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        template_file = Path(template_path)

        if template_file.suffix.lower() == ".html":
            # HTML template: render with Jinja2, then convert to PDF
            env = Environment(loader=FileSystemLoader(str(template_file.parent)))
            template = env.get_template(template_file.name)
            html_content = template.render(**data)
        else:
            # If non-HTML template, generate a basic HTML report
            html_content = self._generate_default_html(data)

        HTML(string=html_content).write_pdf(output_path)
        return output_path

    def _generate_default_html(self, data: dict) -> str:
        """Generate a default styled HTML report from data."""
        title = data.get("title", "Report")
        subtitle = data.get("subtitle", "")
        sections = data.get("sections", [])

        sections_html = ""
        for section in sections:
            sec_title = section.get("title", "")
            sec_content = section.get("content", "")
            sections_html += f"""
            <div class="section">
                <h2>{sec_title}</h2>
                <p>{sec_content}</p>
            </div>
            """

        # Handle table data
        tables = data.get("tables", {})
        for table_name, table_data in tables.items():
            if not table_data:
                continue
            columns = list(table_data[0].keys()) if table_data else []
            header = "".join(f"<th>{col}</th>" for col in columns)
            rows_html = ""
            for row in table_data:
                cells = "".join(f"<td>{row.get(col, '')}</td>" for col in columns)
                rows_html += f"<tr>{cells}</tr>"
            sections_html += f"""
            <div class="section">
                <h2>{table_name}</h2>
                <table>
                    <thead><tr>{header}</tr></thead>
                    <tbody>{rows_html}</tbody>
                </table>
            </div>
            """

        return f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        @page {{
            size: A4;
            margin: 2cm;
        }}
        body {{
            font-family: 'Noto Sans KR', 'Malgun Gothic', sans-serif;
            color: #333;
            line-height: 1.6;
        }}
        h1 {{
            color: #1a365d;
            border-bottom: 3px solid #2b6cb0;
            padding-bottom: 10px;
        }}
        h2 {{
            color: #2b6cb0;
            margin-top: 30px;
        }}
        .subtitle {{
            color: #666;
            font-size: 14px;
            margin-top: -10px;
        }}
        .section {{
            margin-bottom: 20px;
        }}
        table {{
            width: 100%;
            border-collapse: collapse;
            margin-top: 10px;
        }}
        th {{
            background-color: #2b6cb0;
            color: white;
            padding: 8px 12px;
            text-align: left;
        }}
        td {{
            padding: 8px 12px;
            border-bottom: 1px solid #e2e8f0;
        }}
        tr:nth-child(even) {{
            background-color: #f7fafc;
        }}
    </style>
</head>
<body>
    <h1>{title}</h1>
    {"<p class='subtitle'>" + subtitle + "</p>" if subtitle else ""}
    {sections_html}
</body>
</html>"""
