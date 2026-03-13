from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class ReportCreate(BaseModel):
    name: str
    template_id: int
    source_ids: list[int] = []
    data_mapping: dict[str, Any] = {}
    output_format: Optional[str] = None  # Defaults to template format


class ReportResponse(BaseModel):
    id: int
    user_id: int
    template_id: int
    name: str
    source_ids: list[int]
    data_mapping: dict[str, Any]
    status: str
    output_path: Optional[str]
    output_format: Optional[str]
    error_message: Optional[str]
    file_size: Optional[int]
    generation_time: Optional[float]
    version: int
    parent_id: Optional[int]
    created_at: datetime
    updated_at: Optional[datetime]

    model_config = {"from_attributes": True}


class ReportListResponse(BaseModel):
    items: list[ReportResponse]
    total: int
    page: int
    page_size: int
