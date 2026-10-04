from typing import List
from fastapi import APIRouter, Depends, File, UploadFile
from sqlalchemy.orm import Session
from app.db.session import get_db
from app.schemas.upload_schema import UploadResponse
from app.services.ingestion.ingestion_service import ingest_multiple

router = APIRouter(prefix="/api/upload")


@router.post( "/resumes",response_model=UploadResponse)
async def upload_resumes(
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    uploaded = ingest_multiple(files, db)

    return {
        "uploaded": uploaded,
    }