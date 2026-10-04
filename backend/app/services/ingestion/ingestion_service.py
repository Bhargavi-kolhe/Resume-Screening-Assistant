import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import UPLOAD_DIR, MAX_FILE_SIZE_MB
from app.services.embeddings.embedding_service import embed_chunks
from app.services.embeddings.vector_store import vector_store
from app.services.ingestion.document_loader import load_document
from app.services.ingestion.text_normalizer import normalize_text
from app.services.ingestion.text_splitter import split_text
from app.services.resume_extractor import extract_candidate_name
from app.services.resume_service import create_resume, create_resume_chunks

MAX_FILE_SIZE = MAX_FILE_SIZE_MB * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
PDF_SIGNATURE = b"%PDF-"


def ingest_resume(file: UploadFile, db: Session):
    extension = Path(file.filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format: {extension}",
        )

    file_bytes = file.file.read()

    if len(file_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"{file.filename} exceeds the {MAX_FILE_SIZE_MB}MB limit",
        )

    if extension == ".pdf" and not file_bytes.startswith(PDF_SIGNATURE):
        raise HTTPException(
            status_code=400,
            detail=f"{file.filename} is not a valid PDF document",
        )

    file_id = str(uuid.uuid4())
    stored_filename = f"{file_id}{extension}"
    file_path = UPLOAD_DIR / stored_filename

    with open(file_path, "wb") as f:
        f.write(file_bytes)

    documents = load_document(file_path)

    raw_text = "\n".join(doc.page_content for doc in documents)
    normalized_text = normalize_text(raw_text)
    chunks = split_text(normalized_text)

    candidate_name = extract_candidate_name(normalized_text)

    resume = create_resume(
        db=db,
        filename=file.filename,
        file_path=str(file_path),
        candidate_name=candidate_name,
    )

    create_resume_chunks(
        db=db,
        resume_id=resume.id,
        chunks=chunks,
    )

    embeddings = embed_chunks(chunks)

    vector_store.add_chunks(
        resume_id=str(resume.id),
        chunks=chunks,
        embeddings=embeddings,
    )

    return {
        "resume_id": str(resume.id),
        "filename": file.filename,
        "candidate_name": candidate_name,
        "chunks": len(chunks),
    }


def ingest_multiple(files: list[UploadFile], db: Session):
    return [ingest_resume(file, db) for file in files]