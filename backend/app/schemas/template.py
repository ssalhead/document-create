from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel


class TemplateCreate(BaseModel):
    name: str
    description: Optional[str] = None
    format: str  # docx | pptx | xlsx | pdf
    schema_def: Optional[dict[str, Any]] = None  # variable definitions


class TemplateResponse(BaseModel):
    id: int
    user_id: int
    name: str
    description: Optional[str]
    format: str
    file_path: str
    schema_def: Optional[dict[str, Any]] = None
    style_analysis: Optional[dict[str, Any]] = None
    created_at: datetime
    updated_at: Optional[datetime]

    model_config = {"from_attributes": True, "populate_by_name": True}

    @classmethod
    def model_validate(cls, obj, **kwargs):
        # Map 'schema' field from ORM to 'schema_def'
        if hasattr(obj, "schema"):
            obj.__dict__["schema_def"] = obj.schema
        return super().model_validate(obj, **kwargs)
