from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.db import Base


class Report(Base):
    __tablename__ = "reports"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    template_id = Column(Integer, ForeignKey("templates.id"), nullable=False)
    name = Column(String, nullable=False)
    source_ids = Column(JSON, nullable=False, default=list)  # List of data source IDs
    data_mapping = Column(JSON, nullable=False, default=dict)  # source -> template variable mapping
    status = Column(String, default="pending")  # pending | processing | completed | failed
    output_path = Column(String, nullable=True)
    output_format = Column(String, nullable=True)  # docx | pptx | xlsx | pdf
    error_message = Column(Text, nullable=True)
    file_size = Column(Integer, nullable=True)
    generation_time = Column(Float, nullable=True)  # seconds
    version = Column(Integer, default=1)
    parent_id = Column(Integer, ForeignKey("reports.id"), nullable=True)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    # Relationships
    owner = relationship("User", back_populates="reports")
    template = relationship("DocumentTemplate", back_populates="reports")
    parent = relationship("Report", remote_side=[id], backref="versions_list")
