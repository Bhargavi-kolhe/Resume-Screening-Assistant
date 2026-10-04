import uuid

from sqlalchemy.orm import Session

from app.models.job import Job
from app.schemas.job_schema import JobCreate, JobUpdate


def create_job(db: Session, payload: JobCreate) -> Job:
    job = Job(
        title=payload.title,
        company=payload.company,
        location=payload.location,
        experience_required=payload.experience_required,
        employment_type=payload.employment_type,
        description=payload.description,
        responsibilities=payload.responsibilities,
        required_skills=payload.required_skills,
        preferred_skills=payload.preferred_skills,
        education=payload.education,
        salary_range=payload.salary_range,
        remote=payload.remote,
        summary=payload.description[:500] if payload.description else None,
    )

    db.add(job)
    db.commit()
    db.refresh(job)

    return job


def list_jobs(db: Session):
    return db.query(Job).order_by(Job.created_at.desc()).all()


def get_job(db: Session, job_id: uuid.UUID):
    return db.query(Job).filter(Job.id == job_id).first()


def update_job(
    db: Session,
    job_id: uuid.UUID,
    payload: JobUpdate,
):
    job = get_job(db, job_id)

    if not job:
        return None

    for key, value in payload.model_dump(exclude_unset=True).items():
        setattr(job, key, value)

    db.commit()
    db.refresh(job)

    return job


def delete_job(db: Session, job_id: uuid.UUID):
    job = get_job(db, job_id)

    if not job:
        return False

    db.delete(job)
    db.commit()

    return True