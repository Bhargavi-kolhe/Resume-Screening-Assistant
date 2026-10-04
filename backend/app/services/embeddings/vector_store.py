import json

import faiss
import numpy as np

from app.core.config import (
    FAISS_INDEX_PATH,
    FAISS_METADATA_PATH,
)


class ResumeVectorStore:
    def __init__(self, dimension: int = 384):
        self.dimension = dimension

        if FAISS_INDEX_PATH.exists():
            self.index = faiss.read_index(str(FAISS_INDEX_PATH))
        else:
            self.index = faiss.IndexFlatIP(dimension)

        if FAISS_METADATA_PATH.exists():
            with open(FAISS_METADATA_PATH, "r") as f:
                self.metadata = json.load(f)
        else:
            self.metadata = []

    def add_chunks(
        self,
        resume_id: str,
        chunks: list[str],
        embeddings: list[list[float]],
    ):
        vectors = np.array(embeddings, dtype="float32")

        self.index.add(vectors)

        for chunk_index, chunk_text in enumerate(chunks):
            self.metadata.append(
                {
                    "resume_id": resume_id,
                    "chunk_index": chunk_index,
                    "chunk_text": chunk_text,
                }
            )

        self.save()

    def search(
        self,
        embedding: list[float],
        top_k: int = 10,
    ):
        if self.index.ntotal == 0:
            return []

        vector = np.array([embedding], dtype="float32")

        scores, indices = self.index.search(vector, top_k)

        results = []

        for score, idx in zip(scores[0], indices[0]):
            if idx == -1:
                continue

            results.append(
                {
                    "resume_id": self.metadata[idx]["resume_id"],
                    "chunk_index": self.metadata[idx]["chunk_index"],
                    "chunk_text": self.metadata[idx]["chunk_text"],
                    "score": float(score),
                }
            )

        return results

    def save(self):
        faiss.write_index(
            self.index,
            str(FAISS_INDEX_PATH),
        )

        with open(FAISS_METADATA_PATH, "w") as f:
            json.dump(
                self.metadata,
                f,
                indent=2,
            )


vector_store = ResumeVectorStore()