from app.services.embeddings.embedding_service import embed_text
from app.services.embeddings.vector_store import vector_store


def retrieve_for_query(
    query: str,
    top_k: int = 10,
):
    embedding = embed_text(query)

    results = vector_store.search(
        embedding=embedding,
        top_k=top_k,
    )

    return {
        "query": query,
        "results": results,
    }


def retrieve_for_queries(
    queries: list[str],
    top_k: int = 10,
):
    return [
        retrieve_for_query(
            query=query,
            top_k=top_k,
        )
        for query in queries
    ]