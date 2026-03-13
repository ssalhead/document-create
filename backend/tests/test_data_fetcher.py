"""Tests for data fetchers."""
import json
import pytest
from pathlib import Path

from app.services.data_fetcher import FileFetcher


class TestFileFetcher:
    def test_parse_csv(self, tmp_path):
        csv_path = tmp_path / "test.csv"
        csv_path.write_text("name,age,city\nAlice,30,Seoul\nBob,25,Busan\n")

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(csv_path))
        assert result.columns == ["name", "age", "city"]
        assert len(result.rows) == 2
        assert result.rows[0]["name"] == "Alice"

    def test_parse_json_array(self, tmp_path):
        json_path = tmp_path / "test.json"
        data = [{"name": "Alice", "score": 95}, {"name": "Bob", "score": 87}]
        json_path.write_text(json.dumps(data))

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(json_path))
        assert "name" in result.columns
        assert len(result.rows) == 2

    def test_parse_json_nested(self, tmp_path):
        json_path = tmp_path / "test.json"
        data = {"items": [{"id": 1, "val": "a"}, {"id": 2, "val": "b"}]}
        json_path.write_text(json.dumps(data))

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(json_path))
        assert len(result.rows) == 2

    def test_parse_text(self, tmp_path):
        txt_path = tmp_path / "test.txt"
        txt_path.write_text("Line 1\nLine 2\nLine 3\n")

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(txt_path))
        assert len(result.rows) == 3
        assert result.columns == ["line", "text"]

    def test_parse_excel(self, tmp_path):
        from openpyxl import Workbook
        xlsx_path = tmp_path / "test.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["Name", "Value"])
        ws.append(["Item1", 100])
        ws.append(["Item2", 200])
        wb.save(str(xlsx_path))

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(xlsx_path))
        assert "Name" in result.columns
        assert len(result.rows) == 2

    def test_parse_docx(self, tmp_path):
        from docx import Document
        docx_path = tmp_path / "test.docx"
        doc = Document()
        doc.add_paragraph("Hello World")
        doc.add_paragraph("Second paragraph")
        doc.save(str(docx_path))

        fetcher = FileFetcher()
        result = fetcher.fetch({}, file_path=str(docx_path))
        assert len(result.rows) >= 2
        assert any("Hello World" in row.get("text", "") for row in result.rows)

    def test_unsupported_format(self, tmp_path):
        file_path = tmp_path / "test.xyz"
        file_path.write_text("data")

        fetcher = FileFetcher()
        with pytest.raises(ValueError, match="Unsupported"):
            fetcher.fetch({}, file_path=str(file_path))

    def test_missing_file(self):
        fetcher = FileFetcher()
        with pytest.raises(FileNotFoundError):
            fetcher.fetch({}, file_path="/nonexistent/file.csv")
