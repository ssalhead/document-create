"""Data fetcher - Strategy pattern for different data source types."""
import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from bs4 import BeautifulSoup
from sqlalchemy import create_engine, text

from app.models.source import DataSource
from app.schemas.source import DataPreview


class BaseFetcher(ABC):
    @abstractmethod
    def fetch(self, config: dict, file_path: str | None = None, limit: int = 100) -> DataPreview:
        pass


class SQLFetcher(BaseFetcher):
    def fetch(self, config: dict, file_path: str | None = None, limit: int = 100) -> DataPreview:
        conn_str = config.get("connection_string", "")
        query = config.get("query", "")
        if not conn_str or not query:
            raise ValueError("connection_string and query are required for SQL sources")

        engine = create_engine(conn_str)
        with engine.connect() as conn:
            result = conn.execute(text(query))
            columns = list(result.keys())
            all_rows = [dict(zip(columns, row)) for row in result.fetchall()]
            return DataPreview(
                columns=columns,
                rows=all_rows[:limit],
                total_rows=len(all_rows),
            )


class APIFetcher(BaseFetcher):
    def fetch(self, config: dict, file_path: str | None = None, limit: int = 100) -> DataPreview:
        url = config.get("url", "")
        method = config.get("method", "GET").upper()
        headers = config.get("headers", {})
        params = config.get("params", {})
        body = config.get("body")

        if not url:
            raise ValueError("url is required for API sources")

        with httpx.Client(timeout=30) as client:
            if method == "GET":
                resp = client.get(url, headers=headers, params=params)
            elif method == "POST":
                resp = client.post(url, headers=headers, params=params, json=body)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")

            resp.raise_for_status()
            data = resp.json()

        # Handle both list and dict responses
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            # Try common patterns: data.items, data.results, data.data
            for key in ("items", "results", "data", "records"):
                if key in data and isinstance(data[key], list):
                    rows = data[key]
                    break
            else:
                rows = [data]
        else:
            rows = [{"value": data}]

        if rows:
            columns = list(rows[0].keys()) if isinstance(rows[0], dict) else ["value"]
        else:
            columns = []

        return DataPreview(
            columns=columns,
            rows=rows[:limit],
            total_rows=len(rows),
        )


class WebFetcher(BaseFetcher):
    def fetch(self, config: dict, file_path: str | None = None, limit: int = 100) -> DataPreview:
        url = config.get("url", "")
        selectors = config.get("selectors", {})  # {"column_name": "css_selector"}

        if not url:
            raise ValueError("url is required for web sources")

        with httpx.Client(timeout=30) as client:
            resp = client.get(url)
            resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "html.parser")

        if selectors:
            # Extract data using CSS selectors
            columns = list(selectors.keys())
            max_items = 0
            col_data: dict[str, list[str]] = {}
            for col, selector in selectors.items():
                elements = soup.select(selector)
                col_data[col] = [el.get_text(strip=True) for el in elements]
                max_items = max(max_items, len(col_data[col]))

            rows = []
            for i in range(min(max_items, limit)):
                row = {}
                for col in columns:
                    row[col] = col_data[col][i] if i < len(col_data[col]) else ""
                rows.append(row)
        else:
            # Default: extract all tables
            tables = soup.find_all("table")
            if tables:
                df = pd.read_html(str(tables[0]))[0]
                columns = [str(c) for c in df.columns.tolist()]
                rows = df.head(limit).to_dict("records")
            else:
                # Extract all text paragraphs
                paragraphs = soup.find_all("p")
                columns = ["text"]
                rows = [{"text": p.get_text(strip=True)} for p in paragraphs[:limit]]

        return DataPreview(
            columns=columns,
            rows=rows[:limit],
            total_rows=len(rows),
        )


class FileFetcher(BaseFetcher):
    def fetch(self, config: dict, file_path: str | None = None, limit: int = 100) -> DataPreview:
        if not file_path:
            raise ValueError("file_path is required for file sources")

        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"File not found: {file_path}")

        ext = path.suffix.lower()
        parser = self._get_parser(ext)
        return parser(path, limit)

    def _get_parser(self, ext: str):
        parsers = {
            ".csv": self._parse_csv,
            ".tsv": self._parse_tsv,
            ".json": self._parse_json,
            ".xlsx": self._parse_excel,
            ".xls": self._parse_excel,
            ".docx": self._parse_docx,
            ".pptx": self._parse_pptx,
            ".pdf": self._parse_pdf,
            ".txt": self._parse_text,
            ".md": self._parse_text,
        }
        parser = parsers.get(ext)
        if not parser:
            raise ValueError(f"Unsupported file type: {ext}")
        return parser

    def _parse_csv(self, path: Path, limit: int) -> DataPreview:
        df = pd.read_csv(path)
        return self._df_to_preview(df, limit)

    def _parse_tsv(self, path: Path, limit: int) -> DataPreview:
        df = pd.read_csv(path, sep="\t")
        return self._df_to_preview(df, limit)

    def _parse_json(self, path: Path, limit: int) -> DataPreview:
        with open(path) as f:
            data = json.load(f)
        if isinstance(data, list):
            df = pd.json_normalize(data)
        elif isinstance(data, dict):
            for key in ("items", "results", "data", "records"):
                if key in data and isinstance(data[key], list):
                    df = pd.json_normalize(data[key])
                    break
            else:
                df = pd.json_normalize([data])
        else:
            df = pd.DataFrame({"value": [data]})
        return self._df_to_preview(df, limit)

    def _parse_excel(self, path: Path, limit: int) -> DataPreview:
        df = pd.read_excel(path, engine="openpyxl")
        return self._df_to_preview(df, limit)

    def _parse_docx(self, path: Path, limit: int) -> DataPreview:
        from docx import Document
        doc = Document(str(path))
        rows = []
        # Extract paragraphs
        for para in doc.paragraphs:
            if para.text.strip():
                rows.append({"type": "paragraph", "style": para.style.name, "text": para.text})
        # Extract tables
        for i, table in enumerate(doc.tables):
            for row in table.rows:
                cells = [cell.text for cell in row.cells]
                rows.append({"type": "table_row", "style": f"table_{i}", "text": " | ".join(cells)})
        return DataPreview(
            columns=["type", "style", "text"],
            rows=rows[:limit],
            total_rows=len(rows),
        )

    def _parse_pptx(self, path: Path, limit: int) -> DataPreview:
        from pptx import Presentation
        prs = Presentation(str(path))
        rows = []
        for slide_idx, slide in enumerate(prs.slides):
            for shape in slide.shapes:
                if shape.has_text_frame:
                    for para in shape.text_frame.paragraphs:
                        if para.text.strip():
                            rows.append({
                                "slide": slide_idx + 1,
                                "shape": shape.name,
                                "text": para.text,
                            })
                if shape.has_table:
                    for row in shape.table.rows:
                        cells = [cell.text for cell in row.cells]
                        rows.append({
                            "slide": slide_idx + 1,
                            "shape": shape.name,
                            "text": " | ".join(cells),
                        })
        return DataPreview(
            columns=["slide", "shape", "text"],
            rows=rows[:limit],
            total_rows=len(rows),
        )

    def _parse_pdf(self, path: Path, limit: int) -> DataPreview:
        import pdfplumber
        rows = []
        with pdfplumber.open(str(path)) as pdf:
            for page_num, page in enumerate(pdf.pages):
                text = page.extract_text()
                if text:
                    for line in text.split("\n"):
                        if line.strip():
                            rows.append({"page": page_num + 1, "text": line.strip()})
                # Extract tables
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        rows.append({
                            "page": page_num + 1,
                            "text": " | ".join(str(c) for c in row if c),
                        })
        return DataPreview(
            columns=["page", "text"],
            rows=rows[:limit],
            total_rows=len(rows),
        )

    def _parse_text(self, path: Path, limit: int) -> DataPreview:
        with open(path) as f:
            lines = f.readlines()
        rows = [{"line": i + 1, "text": line.rstrip()} for i, line in enumerate(lines) if line.strip()]
        return DataPreview(
            columns=["line", "text"],
            rows=rows[:limit],
            total_rows=len(rows),
        )

    def _df_to_preview(self, df: pd.DataFrame, limit: int) -> DataPreview:
        columns = [str(c) for c in df.columns.tolist()]
        total = len(df)
        rows = df.head(limit).fillna("").to_dict("records")
        return DataPreview(columns=columns, rows=rows, total_rows=total)


# Fetcher registry
_fetchers: dict[str, BaseFetcher] = {
    "sql_database": SQLFetcher(),
    "rest_api": APIFetcher(),
    "website": WebFetcher(),
    "file_upload": FileFetcher(),
}


def fetch_data(source: DataSource, limit: int = 100) -> DataPreview:
    fetcher = _fetchers.get(source.source_type)
    if not fetcher:
        raise ValueError(f"Unknown source type: {source.source_type}")
    return fetcher.fetch(source.config, file_path=source.file_path, limit=limit)
