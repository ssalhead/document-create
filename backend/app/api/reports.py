import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.report import Report
from app.models.template import DocumentTemplate
from app.schemas.report import ReportCreate, ReportResponse, ReportListResponse
from app.services.report_service import generate_report_sync

router = APIRouter()


@router.post("", response_model=ReportResponse, status_code=201)
async def create_report(
    report_in: ReportCreate,
    db: Session = Depends(get_db),
):
    # Verify template exists
    template = db.query(DocumentTemplate).filter(
        DocumentTemplate.id == report_in.template_id,
        DocumentTemplate.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    output_format = report_in.output_format or template.format

    report = Report(
        user_id=settings.DEFAULT_USER_ID,
        template_id=report_in.template_id,
        name=report_in.name,
        source_ids=report_in.source_ids,
        data_mapping={},
        prompt=report_in.prompt,
        output_format=output_format,
        status="pending",
        skip_cache=report_in.skip_cache,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    if settings.USE_CELERY:
        from app.tasks.generate import generate_report_task
        generate_report_task.delay(report.id)
    else:
        # Synchronous generation
        generate_report_sync(report.id, db)
        db.refresh(report)

    return report


@router.get("", response_model=ReportListResponse)
async def list_reports(
    page: int = 1,
    page_size: int = 20,
    status: str = None,
    db: Session = Depends(get_db),
):
    query = db.query(Report).filter(Report.user_id == settings.DEFAULT_USER_ID)
    if status:
        query = query.filter(Report.status == status)
    total = query.count()
    items = query.order_by(Report.created_at.desc()).offset(
        (page - 1) * page_size
    ).limit(page_size).all()
    return ReportListResponse(items=items, total=total, page=page, page_size=page_size)


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(report_id: int, db: Session = Depends(get_db)):
    report = db.query(Report).filter(
        Report.id == report_id,
        Report.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


@router.get("/{report_id}/download")
async def download_report(report_id: int, db: Session = Depends(get_db)):
    report = db.query(Report).filter(
        Report.id == report_id,
        Report.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")
    if report.status != "completed":
        raise HTTPException(status_code=400, detail=f"Report status is '{report.status}', not ready for download")
    if not report.output_path or not Path(report.output_path).exists():
        raise HTTPException(status_code=404, detail="Report file not found")

    ext = Path(report.output_path).suffix
    filename = f"{report.name}{ext}"
    return FileResponse(
        path=report.output_path,
        filename=filename,
        media_type="application/octet-stream",
    )


@router.post("/{report_id}/regenerate", response_model=ReportResponse, status_code=201)
async def regenerate_report(report_id: int, db: Session = Depends(get_db)):
    original = db.query(Report).filter(
        Report.id == report_id,
        Report.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not original:
        raise HTTPException(status_code=404, detail="Report not found")

    # Find max version among siblings
    root_id = original.parent_id or original.id
    max_version = db.query(Report).filter(
        (Report.id == root_id) | (Report.parent_id == root_id)
    ).count()

    new_report = Report(
        user_id=settings.DEFAULT_USER_ID,
        template_id=original.template_id,
        name=original.name,
        source_ids=original.source_ids,
        data_mapping=original.data_mapping,
        prompt=original.prompt,
        output_format=original.output_format,
        status="pending",
        version=max_version + 1,
        parent_id=root_id,
    )
    db.add(new_report)
    db.commit()
    db.refresh(new_report)

    if settings.USE_CELERY:
        from app.tasks.generate import generate_report_task
        generate_report_task.delay(new_report.id)
    else:
        generate_report_sync(new_report.id, db)
        db.refresh(new_report)

    return new_report


@router.get("/{report_id}/versions", response_model=list[ReportResponse])
async def list_versions(report_id: int, db: Session = Depends(get_db)):
    report = db.query(Report).filter(
        Report.id == report_id,
        Report.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not report:
        raise HTTPException(status_code=404, detail="Report not found")

    root_id = report.parent_id or report.id
    versions = db.query(Report).filter(
        (Report.id == root_id) | (Report.parent_id == root_id)
    ).order_by(Report.version.desc()).all()
    return versions
