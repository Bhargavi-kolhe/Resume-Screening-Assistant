from collections import defaultdict


def reciprocal_rank_fusion(
    retrieval_results: list[dict],
    k: int = 60,
):
    scores = defaultdict(float)
    chunk_lookup = {}

    for query_result in retrieval_results:
        results = query_result.get("results", [])

        for rank, result in enumerate(results, start=1):
            chunk_key = (
                result["resume_id"],
                result["chunk_index"],
            )

            scores[chunk_key] += 1.0 / (k + rank)
            chunk_lookup[chunk_key] = result

    fused_results = []

    for chunk_key, score in scores.items():
        result = dict(chunk_lookup[chunk_key])
        result["rrf_score"] = score
        fused_results.append(result)

    fused_results.sort(
        key=lambda x: x["rrf_score"],
        reverse=True,
    )

    return fused_results