"""Celery tasks for async report generation."""
from celery import Celery

from app.config import settings

celery_app = Celery(
    "report_generator",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
)


@celery_app.task(bind=True, max_retries=3)
def generate_report_task(self, report_id: int):
    """Generate a report asynchronously via Celery."""
    try:
        from app.services.report_service import generate_report_sync
        generate_report_sync(report_id)
    except Exception as exc:
        self.retry(exc=exc, countdown=5)
