import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict


class JobCreate(BaseModel):
    title: str
    company: str
    location: Optional[str] = None
    experience_required: Optional[str] = None
    employment_type: Optional[str] = None
    description: str
    responsibilities: List[str] = []
    required_skills: List[str] = []
    preferred_skills: List[str] = []
    education: Optional[str] = None
    salary_range: Optional[str] = None
    remote: bool = False


class JobUpdate(BaseModel):
    title: Optional[str] = None
    company: Optional[str] = None
    location: Optional[str] = None
    experience_required: Optional[str] = None
    employment_type: Optional[str] = None
    description: Optional[str] = None
    responsibilities: Optional[List[str]] = None
    required_skills: Optional[List[str]] = None
    preferred_skills: Optional[List[str]] = None
    education: Optional[str] = None
    salary_range: Optional[str] = None
    remote: Optional[bool] = None


class JobResponse(BaseModel):
    id: uuid.UUID
    title: str
    company: str
    location: Optional[str] = None
    experience_required: Optional[str] = None
    employment_type: Optional[str] = None
    description: str
    summary: Optional[str] = None
    responsibilities: List[str]
    required_skills: List[str]
    preferred_skills: List[str]
    education: Optional[str] = None
    salary_range: Optional[str] = None
    remote: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)