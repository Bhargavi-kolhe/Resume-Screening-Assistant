
import json
import os
import sys
import time
from pathlib import Path

import faiss
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

# Project paths
ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
DATA = ROOT / "datasets" / "candidate_matching_synthetic"
RESULTS = ROOT / "experiments" / "results"

RESULTS.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(BACKEND))
load_dotenv(BACKEND / ".env")

# Use the existing query-decomposition implementation.
from app.services.retrieval.query_decomposer import (
    decompose_job_description,
)

RANDOM_SEED = 42
NUM_JOBS = 20
TOP_K = 100
METRIC_K = 5
RRF_K = 60


def read_jsonl(path):
    with open(path, "r", encoding="utf-8") as file:
        return [json.loads(line) for line in file if line.strip()]


def as_list(value):
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, np.ndarray):
        return value.tolist()
    return [str(value)]


def resume_to_text(resume):
    skills = ", ".join(map(str, as_list(resume.get("skills"))))
    bullets = " ".join(map(str, as_list(resume.get("experience_bullets"))))

    return (
        f"Role: {resume.get('role', '')}. "
        f"Seniority: {resume.get('seniority', '')}. "
        f"Years of experience: {resume.get('years_experience', '')}. "
        f"Industry: {resume.get('industry', '')}. "
        f"Education: {resume.get('education', '')}. "
        f"Skills: {skills}. "
        f"Summary: {resume.get('summary', '')}. "
        f"Experience: {bullets}"
    )


def job_to_text(job):
    must = ", ".join(map(str, as_list(job.get("must_have_skills"))))
    nice = ", ".join(map(str, as_list(job.get("nice_to_have_skills"))))
    responsibilities = " ".join(
        map(str, as_list(job.get("responsibilities")))
    )
    requirements = " ".join(map(str, as_list(job.get("requirements"))))

    return (
        f"Job title: {job.get('job_title', '')}. "
        f"Seniority: {job.get('seniority', '')}. "
        f"Industry: {job.get('industry', '')}. "
        f"Description: {job.get('description', '')}. "
        f"Required skills: {must}. "
        f"Preferred skills: {nice}. "
        f"Responsibilities: {responsibilities}. "
        f"Requirements: {requirements}"
    )


def retrieve(index, query_vector, resume_ids, top_k):
    k = min(top_k, len(resume_ids))
    scores, indices = index.search(query_vector, k)

    ranked = []
    for score, idx in zip(scores[0], indices[0]):
        if idx >= 0:
            ranked.append((resume_ids[int(idx)], float(score)))
    return ranked


def rrf_fuse(query_rankings, k=60):
    scores = {}

    for ranking in query_rankings:
        seen_in_query = set()

        for rank, (resume_id, _) in enumerate(ranking, start=1):
            # Count each resume only once per query.
            if resume_id in seen_in_query:
                continue
            seen_in_query.add(resume_id)
            scores[resume_id] = scores.get(resume_id, 0.0) + 1.0 / (k + rank)

    return sorted(scores.items(), key=lambda item: item[1], reverse=True)


def ranking_metrics(ranked_ids, relevant_ids, k=5):
    relevant = set(relevant_ids)
    top = ranked_ids[:k]

    hits = [1 if rid in relevant else 0 for rid in top]
    hit_count = sum(hits)

    precision = hit_count / k
    recall = hit_count / len(relevant) if relevant else 0.0

    reciprocal_rank = 0.0
    for rank, hit in enumerate(hits, start=1):
        if hit:
            reciprocal_rank = 1.0 / rank
            break

    dcg = sum(
        hit / np.log2(rank + 1)
        for rank, hit in enumerate(hits, start=1)
    )

    ideal_hits = min(len(relevant), k)
    idcg = sum(
        1.0 / np.log2(rank + 1)
        for rank in range(1, ideal_hits + 1)
    )

    ndcg = dcg / idcg if idcg else 0.0

    return {
        "precision_at_5": precision,
        "recall_at_5": recall,
        "mrr_at_5": reciprocal_rank,
        "ndcg_at_5": ndcg,
        "relevant_found_at_5": hit_count,
        "relevant_total": len(relevant),
    }


def main():
    print("Loading synthetic dataset...")

    resumes = read_jsonl(DATA / "resumes.jsonl")
    jobs = read_jsonl(DATA / "jobs.jsonl")
    matches = read_jsonl(DATA / "matches.jsonl")

    resume_ids = [row["resume_id"] for row in resumes]
    resume_texts = [resume_to_text(row) for row in resumes]

    job_by_id = {row["job_id"]: row for row in jobs}
    relevant_by_job = {
        row["job_id"]: set(map(str, as_list(row["relevant_resume_ids"])))
        for row in matches
    }

    eligible_job_ids = sorted(set(job_by_id) & set(relevant_by_job))
    rng = np.random.default_rng(RANDOM_SEED)

    if len(eligible_job_ids) < NUM_JOBS:
        raise ValueError("Not enough jobs with match labels.")

    chosen_ids = sorted(
        rng.choice(eligible_job_ids, size=NUM_JOBS, replace=False).tolist()
    )

    print(f"Resumes: {len(resumes)}")
    print(f"Jobs with labels: {len(eligible_job_ids)}")
    print(f"Selected jobs: {len(chosen_ids)}")

    print("\nLoading embedding model...")
    model = SentenceTransformer("all-MiniLM-L6-v2")

    print("Encoding resumes for isolated FAISS index...")
    start = time.perf_counter()
    vectors = model.encode(
        resume_texts,
        batch_size=64,
        show_progress_bar=True,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    encoding_seconds = time.perf_counter() - start

    vectors = np.asarray(vectors, dtype="float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    print(f"Index contains {index.ntotal} resumes.")
    print(f"Resume encoding time: {encoding_seconds:.2f} seconds.")

    rows = []

    for number, job_id in enumerate(chosen_ids, start=1):
        job = job_by_id[job_id]
        job_text = job_to_text(job)
        relevant_ids = relevant_by_job[job_id]

        print(f"\n[{number}/{len(chosen_ids)}] Job {job_id}: {job.get('job_title', '')}")

        # Baseline: one embedding for the complete job description.
        start = time.perf_counter()
        job_vector = model.encode(
            [job_text],
            normalize_embeddings=True,
            convert_to_numpy=True,
        ).astype("float32")

        baseline_ranking = retrieve(
            index, job_vector, resume_ids, TOP_K
        )
        baseline_seconds = time.perf_counter() - start

        # Proposed: decompose the job description, retrieve per query, fuse.
        proposed_start = time.perf_counter()
        decomposition_start = time.perf_counter()

        queries = decompose_job_description(job_text)
        decomposition_seconds = time.perf_counter() - decomposition_start

        # Empty output is treated as a full-JD fallback and recorded.
        if not queries:
            queries = [job_text]

        query_rankings = []
        retrieval_start = time.perf_counter()

        query_vectors = model.encode(
            queries,
            batch_size=16,
            normalize_embeddings=True,
            convert_to_numpy=True,
        ).astype("float32")

        for query_vector in query_vectors:
            query_rankings.append(
                retrieve(
                    index,
                    query_vector.reshape(1, -1),
                    resume_ids,
                    TOP_K,
                )
            )

        proposed_retrieval_seconds = time.perf_counter() - retrieval_start
        fused_ranking = rrf_fuse(query_rankings, k=RRF_K)
        proposed_seconds = time.perf_counter() - proposed_start

        rankings = {
            "baseline": baseline_ranking,
            "proposed_rrf": fused_ranking,
        }

        for method, ranking in rankings.items():
            ranked_ids = [rid for rid, _ in ranking]
            metrics = ranking_metrics(
                ranked_ids, relevant_ids, METRIC_K
            )

            rows.append({
                "job_id": job_id,
                "job_title": job.get("job_title", ""),
                "method": method,
                "num_queries": 1 if method == "baseline" else len(queries),
                "decomposition_seconds": (
                    0.0 if method == "baseline" else decomposition_seconds
                ),
                "retrieval_seconds": (
                    baseline_seconds
                    if method == "baseline"
                    else proposed_retrieval_seconds
                ),
                "method_total_seconds": (
                    baseline_seconds
                    if method == "baseline"
                    else proposed_seconds
                ),
                "resume_encoding_seconds_shared": encoding_seconds,
                "top_5_resume_ids": json.dumps(ranked_ids[:5]),
                "top_5_relevant_count": metrics["relevant_found_at_5"],
                **metrics,
            })

        print(
            f"Baseline: {baseline_seconds:.2f}s; "
            f"decomposition: {decomposition_seconds:.2f}s; "
            f"proposed retrieval: {proposed_retrieval_seconds:.2f}s; "
            f"queries: {len(queries)}"
        )

    results = pd.DataFrame(rows)
    per_job_path = RESULTS / "synthetic_per_job_results.csv"
    summary_path = RESULTS / "synthetic_summary.csv"

    results.to_csv(per_job_path, index=False)

    metric_columns = [
        "precision_at_5",
        "recall_at_5",
        "mrr_at_5",
        "ndcg_at_5",
        "method_total_seconds",
        "retrieval_seconds",
        "decomposition_seconds",
    ]

    summary = results.groupby("method")[metric_columns].mean().reset_index()
    summary["jobs_evaluated"] = NUM_JOBS
    summary["random_seed"] = RANDOM_SEED
    summary["candidate_pool_size"] = len(resumes)
    summary["top_k_retrieval"] = TOP_K
    summary["metric_k"] = METRIC_K
    summary["rrf_k"] = RRF_K
    summary["embedding_model"] = "all-MiniLM-L6-v2"

    summary.to_csv(summary_path, index=False)

    print("\n=== Mean results across selected jobs ===")
    print(summary.to_string(index=False))
    print(f"\nPer-job results: {per_job_path}")
    print(f"Summary results: {summary_path}")
    print(
        "\nNote: these results measure retrieval only. "
        "Gemini candidate assessment is not included."
    )


if __name__ == "__main__":
    main()
