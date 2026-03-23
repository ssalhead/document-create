"""Report generation service - orchestrates AI-powered report generation."""
import logging
import time
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models.report import Report

logger = logging.getLogger(__name__)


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
            from app.services.agents.orchestrator import run_pipeline
            output_path = run_pipeline(report, db)

            # Update report with results
            output_file = Path(output_path)
            report.status = "completed"
            report.progress_step = None
            report.output_path = output_path
            report.file_size = output_file.stat().st_size if output_file.exists() else None
            report.generation_time = round(time.time() - start_time, 2)

        except Exception as e:
            logger.exception("Report generation failed for report %d", report_id)
            report.status = "failed"
            report.progress_step = None
            report.error_message = str(e)
            report.generation_time = round(time.time() - start_time, 2)

        db.commit()

    finally:
        if own_session:
            db.close()
