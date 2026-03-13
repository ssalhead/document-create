"""Word document generator using docxtpl (Jinja2-based, preserves formatting)."""
from docxtpl import DocxTemplate

from app.services.generators.base import BaseGenerator


class DocxGenerator(BaseGenerator):
    def generate(self, template_path: str, data: dict, output_path: str) -> str:
        doc = DocxTemplate(template_path)
        doc.render(data)
        doc.save(output_path)
        return output_path
