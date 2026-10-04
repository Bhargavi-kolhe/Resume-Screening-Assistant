from pydantic import BaseModel


class UploadedResume(BaseModel):
    resume_id: str
    filename: str
    chunks: int


class UploadResponse(BaseModel):
    uploaded: list[UploadedResume]