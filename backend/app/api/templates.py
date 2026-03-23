import logging
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.template import DocumentTemplate
from app.schemas.template import TemplateResponse

logger = logging.getLogger(__name__)

router = APIRouter()

SUPPORTED_FORMATS = {"docx", "pptx", "xlsx", "pdf", "html"}
EXT_TO_FORMAT = {
    ".docx": "docx",
    ".pptx": "pptx",
    ".xlsx": "xlsx",
    ".pdf": "pdf",
    ".html": "pdf",  # HTML templates produce PDF
}


@router.post("", response_model=TemplateResponse, status_code=201)
async def upload_template(
    name: str = Form(...),
    description: str = Form(None),
    schema_def: str = Form(None),  # JSON string
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    ext = Path(file.filename).suffix.lower()
    fmt = EXT_TO_FORMAT.get(ext)
    if not fmt:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported template format: {ext}. Supported: {', '.join(EXT_TO_FORMAT.keys())}",
        )

    file_id = uuid.uuid4().hex[:12]
    save_path = settings.TEMPLATE_DIR / f"{file_id}{ext}"
    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    import json
    schema = json.loads(schema_def) if schema_def else None

    # Auto-analyze style for PPTX templates
    style_analysis = None
    if fmt == "pptx":
        try:
            from app.services.agents.style_agent import analyze_pptx_style
            style_analysis = analyze_pptx_style(str(save_path))
            logger.info("Auto-analyzed style for PPTX template: %s", name)
        except Exception as e:
            logger.warning("Failed to auto-analyze PPTX style: %s", e)

    template = DocumentTemplate(
        user_id=settings.DEFAULT_USER_ID,
        name=name,
        description=description,
        format=fmt,
        file_path=str(save_path),
        schema=schema,
        style_analysis=style_analysis,
        template_blueprint=None,  # Will be generated on first report run
        template_skill=None,
        layout_map=None,
    )
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


@router.get("", response_model=list[TemplateResponse])
async def list_templates(db: Session = Depends(get_db)):
    return db.query(DocumentTemplate).filter(
        DocumentTemplate.user_id == settings.DEFAULT_USER_ID
    ).order_by(DocumentTemplate.created_at.desc()).all()


@router.get("/{template_id}", response_model=TemplateResponse)
async def get_template(template_id: int, db: Session = Depends(get_db)):
    template = db.query(DocumentTemplate).filter(
        DocumentTemplate.id == template_id,
        DocumentTemplate.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


@router.delete("/{template_id}", status_code=204)
async def delete_template(template_id: int, db: Session = Depends(get_db)):
    template = db.query(DocumentTemplate).filter(
        DocumentTemplate.id == template_id,
        DocumentTemplate.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    path = Path(template.file_path)
    if path.exists():
        path.unlink()
    db.delete(template)
    db.commit()
