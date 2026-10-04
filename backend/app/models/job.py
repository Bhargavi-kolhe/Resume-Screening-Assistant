import uuid

from sqlalchemy import Boolean, Column, DateTime, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.sql import func
from app.db.database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    title = Column(String, nullable=False)
    company = Column(String, nullable=False)
    location = Column(String)
    experience_required = Column(String)
    employment_type = Column(String)

    description = Column(Text, nullable=False)
    summary = Column(Text)

    responsibilities = Column(JSONB, default=list)
    required_skills = Column(JSONB, default=list)
    preferred_skills = Column(JSONB, default=list)

    education = Column(Text)
    salary_range = Column(String)
    remote = Column(Boolean, default=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())