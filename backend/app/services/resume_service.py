from sqlalchemy.orm import Session

from app.models.resume import Resume
from app.models.resume_chunk import ResumeChunk


def create_resume(
    db: Session,
    filename: str,
    file_path: str,
    candidate_name: str | None = None,
) -> Resume:
    resume = Resume(
        filename=filename,
        file_path=file_path,
        candidate_name=candidate_name,
    )

    db.add(resume)
    db.commit()
    db.refresh(resume)

    return resume

def create_resume_chunks(
    db: Session,
    resume_id,
    chunks: list[str],
) -> list[ResumeChunk]:
    chunk_objects = [
        ResumeChunk(
            resume_id=resume_id,
            chunk_index=index,
            chunk_text=text,
        )
        for index, text in enumerate(chunks)
    ]

    db.add_all(chunk_objects)
    db.commit()

    return chunk_objects