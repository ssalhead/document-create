from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class DataSourceCreate(BaseModel):
    name: str
    description: Optional[str] = None
    source_type: str  # sql_database | rest_api | website | file_upload
    config: dict[str, Any] = {}
    is_shared: bool = False


class DataSourceUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    config: Optional[dict[str, Any]] = None
    is_shared: Optional[bool] = None


class DataSourceResponse(BaseModel):
    id: int
    user_id: int
    name: str
    description: Optional[str]
    source_type: str
    config: dict[str, Any]
    file_path: Optional[str]
    is_shared: bool
    created_at: datetime
    updated_at: Optional[datetime]

    model_config = {"from_attributes": True}


class DataPreview(BaseModel):
    columns: list[str]
    rows: list[dict[str, Any]]
    total_rows: int
