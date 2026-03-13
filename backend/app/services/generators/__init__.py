from app.services.generators.base import BaseGenerator
from app.services.generators.docx_gen import DocxGenerator
from app.services.generators.pptx_gen import PptxGenerator
from app.services.generators.xlsx_gen import XlsxGenerator
from app.services.generators.pdf_gen import PdfGenerator


def get_generator(format: str) -> BaseGenerator:
    generators = {
        "docx": DocxGenerator(),
        "pptx": PptxGenerator(),
        "xlsx": XlsxGenerator(),
        "pdf": PdfGenerator(),
    }
    gen = generators.get(format)
    if not gen:
        raise ValueError(f"Unsupported output format: {format}")
    return gen
