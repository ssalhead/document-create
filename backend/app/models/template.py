from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db import Base


class DocumentTemplate(Base):
    __tablename__ = "templates"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    format = Column(String, nullable=False)  # docx | pptx | xlsx | pdf
    file_path = Column(String, nullable=False)  # Uploaded template file path
    schema = Column(JSON, nullable=True)  # Bindable variable names & types
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    # Relationships
    owner = relationship("User", back_populates="templates")
    reports = relationship("Report", back_populates="template", cascade="all, delete-orphan")
