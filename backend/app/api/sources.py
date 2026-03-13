import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.models.source import DataSource
from app.schemas.source import DataSourceCreate, DataSourceResponse, DataSourceUpdate, DataPreview
from app.services.data_fetcher import fetch_data

router = APIRouter()


def _get_source(source_id: int, db: Session) -> DataSource:
    source = db.query(DataSource).filter(
        DataSource.id == source_id,
        DataSource.user_id == settings.DEFAULT_USER_ID,
    ).first()
    if not source:
        raise HTTPException(status_code=404, detail="Data source not found")
    return source


@router.post("", response_model=DataSourceResponse, status_code=201)
async def create_source(
    source: DataSourceCreate,
    db: Session = Depends(get_db),
):
    db_source = DataSource(
        user_id=settings.DEFAULT_USER_ID,
        name=source.name,
        description=source.description,
        source_type=source.source_type,
        config=source.config,
        is_shared=source.is_shared,
    )
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source


@router.post("/upload", response_model=DataSourceResponse, status_code=201)
async def create_file_source(
    name: str = Form(...),
    description: str = Form(None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    ext = Path(file.filename).suffix.lower()
    supported = {".csv", ".json", ".tsv", ".xlsx", ".xls", ".docx", ".pptx", ".pdf", ".txt", ".md"}
    if ext not in supported:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    file_id = uuid.uuid4().hex[:12]
    save_path = settings.UPLOAD_DIR / f"{file_id}{ext}"
    with open(save_path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    db_source = DataSource(
        user_id=settings.DEFAULT_USER_ID,
        name=name,
        description=description,
        source_type="file_upload",
        config={"original_filename": file.filename, "file_ext": ext},
        file_path=str(save_path),
    )
    db.add(db_source)
    db.commit()
    db.refresh(db_source)
    return db_source


@router.get("", response_model=list[DataSourceResponse])
async def list_sources(db: Session = Depends(get_db)):
    return db.query(DataSource).filter(
        DataSource.user_id == settings.DEFAULT_USER_ID
    ).order_by(DataSource.created_at.desc()).all()


@router.get("/{source_id}", response_model=DataSourceResponse)
async def get_source(source_id: int, db: Session = Depends(get_db)):
    return _get_source(source_id, db)


@router.put("/{source_id}", response_model=DataSourceResponse)
async def update_source(
    source_id: int,
    update: DataSourceUpdate,
    db: Session = Depends(get_db),
):
    source = _get_source(source_id, db)
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(source, field, value)
    db.commit()
    db.refresh(source)
    return source


@router.delete("/{source_id}", status_code=204)
async def delete_source(source_id: int, db: Session = Depends(get_db)):
    source = _get_source(source_id, db)
    # Clean up uploaded file if exists
    if source.file_path:
        path = Path(source.file_path)
        if path.exists():
            path.unlink()
    db.delete(source)
    db.commit()


@router.post("/{source_id}/preview", response_model=DataPreview)
async def preview_source(
    source_id: int,
    limit: int = 10,
    db: Session = Depends(get_db),
):
    source = _get_source(source_id, db)
    try:
        data = fetch_data(source, limit=limit)
        return data
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to fetch data: {str(e)}")
