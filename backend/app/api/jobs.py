from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.job_schema import JobCreate, JobUpdate, JobResponse
from app.services import job_service
import uuid

router = APIRouter(
    prefix="/api/jobs",
    tags=["Jobs"],
)


@router.post("", response_model=JobResponse)
def create_job(
    payload: JobCreate,
    db: Session = Depends(get_db),
):
    return job_service.create_job(db, payload)


@router.get("", response_model=list[JobResponse])
def list_jobs(
    db: Session = Depends(get_db),
):
    return job_service.list_jobs(db)


@router.get("/{job_id}", response_model=JobResponse)
def get_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    job = job_service.get_job(db, job_id)

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return job


@router.put("/{job_id}", response_model=JobResponse)
def update_job(
    job_id: uuid.UUID,
    payload: JobUpdate,
    db: Session = Depends(get_db),
):
    job = job_service.update_job(db, job_id, payload)

    if not job:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return job


@router.delete("/{job_id}")
def delete_job(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    success = job_service.delete_job(db, job_id)

    if not success:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return {"message": "Job deleted successfully"}