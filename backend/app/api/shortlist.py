import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services.retrieval.shortlist_service import shortlist_candidates

router = APIRouter(
    prefix="/api/shortlist",
    tags=["Shortlist"],
)


@router.post("/{job_id}")
async def shortlist(
    job_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    result = shortlist_candidates(
        db=db,
        job_id=job_id,
    )

    if result is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found",
        )

    return result