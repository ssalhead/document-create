"""Report generation service - orchestrates data fetching and document generation."""
import time
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models.report import Report
from app.models.source import DataSource
from app.services.data_fetcher import fetch_data
from app.services.generators import get_generator


def generate_report_sync(report_id: int, db: Session = None):
    """Generate report synchronously. Used when Celery is not available."""
    own_session = db is None
    if own_session:
        db = SessionLocal()

    try:
        report = db.query(Report).filter(Report.id == report_id).first()
        if not report:
            return

        report.status = "processing"
        db.commit()

        start_time = time.time()

        try:
            # 1. Fetch data from all configured sources
            merged_data = {}
            data_mapping = report.data_mapping or {}

            for source_id in (report.source_ids or []):
                source = db.query(DataSource).filter(DataSource.id == source_id).first()
                if not source:
                    continue

                preview = fetch_data(source, limit=10000)
                source_key = data_mapping.get(str(source_id), {}).get("key", f"source_{source_id}")
                merged_data[source_key] = {
                    "columns": preview.columns,
                    "rows": preview.rows,
                    "total_rows": preview.total_rows,
                }
                # Also flatten first level for easy template access
                if preview.rows:
                    for col in preview.columns:
                        merged_data[f"{source_key}_{col}"] = [row.get(col) for row in preview.rows]

            # Add any static data from data_mapping
            static_data = data_mapping.get("static", {})
            merged_data.update(static_data)

            # Add slide config for PPTX
            if "_slide_config" in data_mapping:
                merged_data["_slide_config"] = data_mapping["_slide_config"]

            # 2. Get template path
            template = report.template
            if not template:
                raise ValueError("Template not found")

            # 3. Generate output
            output_format = report.output_format or template.format
            generator = get_generator(output_format)

            output_id = uuid.uuid4().hex[:12]
            output_ext = f".{output_format}"
            output_path = str(settings.OUTPUT_DIR / f"{output_id}{output_ext}")

            generator.generate(template.file_path, merged_data, output_path)

            # 4. Update report
            output_file = Path(output_path)
            report.status = "completed"
            report.output_path = output_path
            report.file_size = output_file.stat().st_size if output_file.exists() else None
            report.generation_time = round(time.time() - start_time, 2)

        except Exception as e:
            report.status = "failed"
            report.error_message = str(e)
            report.generation_time = round(time.time() - start_time, 2)

        db.commit()

    finally:
        if own_session:
            db.close()
