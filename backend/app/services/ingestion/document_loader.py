from pathlib import Path

from langchain_core.documents import Document
from langchain_community.document_loaders import PyMuPDFLoader, Docx2txtLoader


def load_document(file_path: Path) -> list[Document]:
    suffix = file_path.suffix.lower()

    if suffix == ".pdf":
        return PyMuPDFLoader(str(file_path)).load()

    if suffix == ".docx":
        return Docx2txtLoader(str(file_path)).load()

    if suffix == ".txt":
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        return [Document(page_content=text)]

    raise ValueError(f"Unsupported file format: {suffix}")