from sentence_transformers import SentenceTransformer


_model = SentenceTransformer("all-MiniLM-L6-v2")


def embed_text(text: str) -> list[float]:
    return _model.encode(
        text,
        normalize_embeddings=True,
    ).tolist()


def embed_chunks(chunks: list[str]) -> list[list[float]]:
    return _model.encode(
        chunks,
        normalize_embeddings=True,
    ).tolist()