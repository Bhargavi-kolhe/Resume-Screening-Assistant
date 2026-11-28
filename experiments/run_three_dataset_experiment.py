
"""
Three-dataset retrieval experiment for Resume-Screening-Assistant.

Run from the project root:
  python experiments/run_three_dataset_experiment.py

Datasets:
  1. Master resumes: retrieval-only, no ground-truth labels.
  2. Synthetic candidate matching: binary relevance metrics.
  3. Vacancy/resume matching: graded relevance from two annotators.

The experiment builds isolated in-memory FAISS indexes and does not
modify the production vector store.
"""
from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

import faiss
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer


SEED = 42
RETRIEVE_K = 100
METRIC_K = 5
RRF_K = 60
EMBED_MODEL = "all-MiniLM-L6-v2"


def clean(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def master_resume_text(record: dict) -> str:
    return "\n".join(
        f"{k}: {clean(v)}"
        for k, v in record.items()
        if v not in (None, "", [], {})
    )


def synthetic_resume_text(r: dict) -> str:
    keys = [
        "role", "seniority", "years_experience", "industry",
        "education", "skills", "summary", "experience_bullets",
    ]
    return "\n".join(
        f"{k}: {clean(r.get(k, ''))}"
        for k in keys
        if r.get(k) not in (None, "", [], {})
    )


def synthetic_job_text(j: dict) -> str:
    keys = [
        "job_title", "seniority", "industry", "description",
        "must_have_skills", "nice_to_have_skills",
        "responsibilities", "requirements",
    ]
    return "\n".join(
        f"{k}: {clean(j.get(k, ''))}"
        for k in keys
        if j.get(k) not in (None, "", [], {})
    )


def read_jsonl(path: Path) -> list[dict]:
    rows = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def ndcg_at_k(
    ranked_ids: list[str],
    relevance: dict[str, float],
    k: int,
) -> float:
    def dcg(vals):
        return sum(
            (2 ** rel - 1) / np.log2(i + 2)
            for i, rel in enumerate(vals)
        )

    got = [
        max(0.0, float(relevance.get(str(x), 0)))
        for x in ranked_ids[:k]
    ]
    ideal = sorted(
        [max(0.0, float(v)) for v in relevance.values()],
        reverse=True,
    )[:k]

    denom = dcg(ideal)
    return float(dcg(got) / denom) if denom else 0.0


def metrics_binary(
    ranked_ids: list[str],
    relevant_ids: set[str],
    k: int,
) -> dict[str, float]:
    top = [str(x) for x in ranked_ids[:k]]
    hits = [
        i for i, x in enumerate(top, start=1)
        if x in relevant_ids
    ]

    precision = len(hits) / k
    recall = (
        len(set(top) & relevant_ids) / len(relevant_ids)
        if relevant_ids else 0.0
    )
    mrr = 1 / hits[0] if hits else 0.0
    relevance = {
        x: (1.0 if x in relevant_ids else 0.0)
        for x in ranked_ids
    }

    return {
        f"precision@{k}": precision,
        f"recall@{k}": recall,
        f"mrr@{k}": mrr,
        f"ndcg@{k}": ndcg_at_k(top, relevance, k),
    }


def metrics_graded(
    ranked_ids: list[str],
    relevance: dict[str, float],
    k: int,
) -> dict[str, float]:
    top = [str(x) for x in ranked_ids[:k]]

    dcg = sum(
        (2 ** max(0.0, relevance.get(x, 0.0)) - 1)
        / np.log2(i + 2)
        for i, x in enumerate(top)
    )
    ideal = sorted(
        [max(0.0, x) for x in relevance.values()],
        reverse=True,
    )[:k]
    idcg = sum(
        (2 ** rel - 1) / np.log2(i + 2)
        for i, rel in enumerate(ideal)
    )

    return {f"ndcg@{k}": float(dcg / idcg) if idcg else 0.0}


def build_index(texts: list[str], model: SentenceTransformer):
    vecs = model.encode(
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=True,
        batch_size=64,
    )
    vecs = np.asarray(vecs, dtype=np.float32)
    index = faiss.IndexFlatIP(vecs.shape[1])
    index.add(vecs)
    return index


def retrieve(
    index,
    model,
    query: str,
    ids: list[str],
    k: int,
) -> list[tuple[str, int, float]]:
    q = model.encode(
        [query],
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    scores, indices = index.search(
        np.asarray(q, dtype=np.float32),
        min(k, len(ids)),
    )

    return [
        (ids[int(ix)], rank, float(score))
        for rank, (ix, score) in enumerate(
            zip(indices[0], scores[0]), start=1
        )
        if int(ix) >= 0
    ]


def rrf_search(
    index,
    model,
    queries: list[str],
    ids: list[str],
    k: int,
) -> list[tuple[str, float]]:
    totals: dict[str, float] = {}

    for query in queries:
        for rid, rank, _ in retrieve(index, model, query, ids, k):
            totals[rid] = (
                totals.get(rid, 0.0) + 1.0 / (RRF_K + rank)
            )

    return sorted(totals.items(), key=lambda x: x[1], reverse=True)


def top5_overlap(
    baseline_ids: list[str],
    proposed_ids: list[str],
) -> tuple[int, float]:
    """Compare the top five IDs returned by the two methods."""
    base_top5 = baseline_ids[:METRIC_K]
    proposed_top5 = proposed_ids[:METRIC_K]

    overlap = len(set(base_top5) & set(proposed_top5))

    # Standard top-5 overlap percentage uses five as the denominator.
    percentage = round(overlap / METRIC_K * 100, 2)

    return overlap, percentage


def load_decomposer(root: Path):
    root = Path(root)
    load_dotenv(root / "backend" / ".env")

    backend_path = str(root / "backend")
    if backend_path not in sys.path:
        sys.path.insert(0, backend_path)

    from app.services.retrieval.query_decomposer import (
        decompose_job_description,
    )

    return decompose_job_description


def safe_decompose(
    decomposer,
    job_text: str,
) -> tuple[list[str], str]:
    try:
        result = decomposer(job_text)

        if isinstance(result, dict):
            result = (
                result.get("queries")
                or result.get("subqueries")
                or result.get("query_list")
                or []
            )

        if isinstance(result, str):
            try:
                result = json.loads(result)
            except Exception:
                result = [result]

        queries = (
            [str(x).strip() for x in result if str(x).strip()]
            if isinstance(result, list) else []
        )

        # Remove duplicate queries while preserving order.
        queries = list(dict.fromkeys(queries))[:6]

        # Require at least 4 distinct queries as specified in the prompt.
        if len(queries) < 4:
            return [job_text], "fallback_insufficient_queries"

        # Reject a response that merely repeats the full job description.
        normalized_job = " ".join(job_text.split()).casefold()
        if any(
            " ".join(q.split()).casefold() == normalized_job
            for q in queries
        ):
            return [job_text], "fallback_contains_full_job_text"

        return queries, "gemini_decomposed"

    except Exception as e:
        return [job_text], "fallback_error:" + type(e).__name__
def run_synthetic(
    root: Path,
    model,
    decomposer,
    outdir: Path,
    jobs_limit: int,
):
    folder = root / "datasets" / "candidate_matching_synthetic"

    resumes = read_jsonl(folder / "resumes.jsonl")
    jobs = read_jsonl(folder / "jobs.jsonl")
    matches = read_jsonl(folder / "matches.jsonl")

    match_map = {
        str(x["job_id"]): set(map(str, x["relevant_resume_ids"]))
        for x in matches
    }

    resume_ids = [str(r["resume_id"]) for r in resumes]
    texts = [synthetic_resume_text(r) for r in resumes]

    print(f"\n[Dataset 2] Encoding {len(resumes)} resumes...")
    index = build_index(texts, model)

    by_id = {
        str(j["job_id"]): j
        for j in jobs
        if str(j["job_id"]) in match_map
    }
    eligible = sorted(
        by_id.values(),
        key=lambda x: str(x["job_id"]),
    )

    rng = np.random.default_rng(SEED)
    if len(eligible) > jobs_limit:
        chosen = sorted(
            rng.choice(
                len(eligible),
                size=jobs_limit,
                replace=False,
            ).tolist()
        )
        eligible = [eligible[i] for i in chosen]

    rows = []

    for n, job in enumerate(eligible, 1):
        jid = str(job["job_id"])
        jtext = synthetic_job_text(job)
        relevant = match_map.get(jid, set())

        t0 = time.perf_counter()
        base = retrieve(index, model, jtext, resume_ids, RETRIEVE_K)
        base_sec = time.perf_counter() - t0

        t1 = time.perf_counter()
        queries, status = safe_decompose(decomposer, jtext)
        proposed = rrf_search(
            index, model, queries, resume_ids, RETRIEVE_K
        )
        prop_sec = time.perf_counter() - t1

        base_ranked = [str(x[0]) for x in base]
        proposed_ranked = [str(x[0]) for x in proposed]

        overlap_count, overlap_percentage = top5_overlap(
            base_ranked, proposed_ranked
        )

        for method, ranked, seconds in [
            ("baseline", base_ranked, base_sec),
            ("proposed_decompose_rrf", proposed_ranked, prop_sec),
        ]:
            m = metrics_binary(ranked, relevant, METRIC_K)

            rows.append({
                "dataset": "candidate_matching_synthetic",
                "job_id": jid,
                "job_title": job.get("job_title", ""),
                "method": method,
                **m,
                "seconds": round(seconds, 4),
                "relevant_count": len(relevant),
                "decomposition_status": (
                    status if method != "baseline" else "not_used"
                ),
                "queries_used": (
                    len(queries) if method != "baseline" else 1
                ),
                "ranked_resume_ids": ";".join(ranked),
                "top5_resume_ids": ";".join(ranked[:METRIC_K]),
                "top5_overlap_count": overlap_count,
                "top5_overlap_percentage": overlap_percentage,
            })

        print(f"  {n}/{len(eligible)} jobs complete: {jid}")

    df = pd.DataFrame(rows)
    df.to_csv(
        outdir / "dataset2_synthetic_per_job.csv",
        index=False,
    )

    summary = df.groupby(["dataset", "method"])[
        [
            f"precision@{METRIC_K}",
            f"recall@{METRIC_K}",
            f"mrr@{METRIC_K}",
            f"ndcg@{METRIC_K}",
            "seconds",
        ]
    ].mean().reset_index()

    summary["jobs_evaluated"] = len(eligible)
    summary.to_csv(
        outdir / "dataset2_synthetic_summary.csv",
        index=False,
    )

    print("\nDataset 2 summary:\n", summary.to_string(index=False))


def extract_docx(path: Path) -> str:
    try:
        from docx import Document
    except ImportError as e:
        raise RuntimeError(
            "Dataset 3 DOCX files need python-docx. "
            "Install with: pip install python-docx"
        ) from e

    doc = Document(str(path))
    parts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]

    for table in doc.tables:
        for row in table.rows:
            parts.append(
                " | ".join(cell.text.strip() for cell in row.cells)
            )

    return "\n".join(parts)


def parse_annotation_arrays(path: Path) -> dict[str, list[list[float]]]:
    text = path.read_text(encoding="utf-8", errors="ignore")
    result = {}

    for annotator in ("ANNOTATOR_1_RANKINGS", "ANNOTATOR_2_RANKINGS"):
        match = re.search(
            annotator + r"\s*=\s*(\[\[.*?\]\])",
            text,
            flags=re.S,
        )
        if not match:
            raise ValueError(f"Could not find {annotator} in {path}")

        arrays = ast.literal_eval(match.group(1))
        result[annotator] = [
            [float(v) for v in row] for row in arrays
        ]

    return result


def run_vacancy(
    root: Path,
    model,
    decomposer,
    outdir: Path,
    jobs_limit: int,
):
    folder = root / "datasets" / "vacancy_resume_matching"
    vacancy_csv = folder / "5_vacancies.csv"
    annotation_file = folder / "annotations-for-the-first-30-vacancies.txt"

    with vacancy_csv.open(
        "r", encoding="utf-8-sig", newline=""
    ) as f:
        vacancies = list(csv.DictReader(f))

    cv_paths = sorted(
        [p for p in folder.glob("*.docx") if p.stem.isdigit()],
        key=lambda p: int(p.stem),
    )

    if not cv_paths:
        cv_paths = sorted(
            [
                p for p in (folder / "CV").glob("*.docx")
                if p.stem.isdigit()
            ],
            key=lambda p: int(p.stem),
        )

    if not cv_paths:
        raise FileNotFoundError(
            f"No numbered DOCX resume files found under {folder}"
        )

    annotations = parse_annotation_arrays(annotation_file)
    a1 = annotations["ANNOTATOR_1_RANKINGS"]
    a2 = annotations["ANNOTATOR_2_RANKINGS"]

    n_annotated = min(len(a1), len(a2), 30, len(cv_paths))

    resumes = [
        {"id": str(i + 1), "text": extract_docx(cv_paths[i])}
        for i in range(len(cv_paths))
    ]
    ids = [r["id"] for r in resumes]

    print(f"\n[Dataset 3] Encoding {len(resumes)} DOCX resumes...")
    index = build_index([r["text"] for r in resumes], model)

    rows = []

    for j, vacancy in enumerate(vacancies[:jobs_limit]):
        jid = str(vacancy.get("id", j + 1))
        title = vacancy.get("job_title", f"Vacancy {jid}")
        jtext = (
            f"Job title: {title}\n"
            f"{vacancy.get('job_description', '')}"
        )

        relevance = {}
        for i in range(n_annotated):
            relevance[str(i + 1)] = (
                (6.0 - a1[i][j]) + (6.0 - a2[i][j])
            ) / 2.0

        t0 = time.perf_counter()
        base = retrieve(index, model, jtext, ids, RETRIEVE_K)
        base_sec = time.perf_counter() - t0

        t1 = time.perf_counter()
        queries, status = safe_decompose(decomposer, jtext)
        proposed = rrf_search(index, model, queries, ids, RETRIEVE_K)
        prop_sec = time.perf_counter() - t1

        base_ranked = [str(x[0]) for x in base]
        proposed_ranked = [str(x[0]) for x in proposed]

        overlap_count, overlap_percentage = top5_overlap(
            base_ranked, proposed_ranked
        )

        for method, ranked, seconds in [
            ("baseline", base_ranked, base_sec),
            ("proposed_decompose_rrf", proposed_ranked, prop_sec),
        ]:
            m = metrics_graded(ranked, relevance, METRIC_K)

            rows.append({
                "dataset": "vacancy_resume_matching",
                "job_id": jid,
                "job_title": title,
                "method": method,
                **m,
                "seconds": round(seconds, 4),
                "annotated_resumes": n_annotated,
                "decomposition_status": (
                    status if method != "baseline" else "not_used"
                ),
                "queries_used": (
                    len(queries) if method != "baseline" else 1
                ),
                "ranked_resume_ids": ";".join(ranked),
                "top5_resume_ids": ";".join(ranked[:METRIC_K]),
                "top5_overlap_count": overlap_count,
                "top5_overlap_percentage": overlap_percentage,
            })

        print(
            f"  Vacancy {j+1}/"
            f"{min(len(vacancies), jobs_limit)} complete: {title}"
        )

    df = pd.DataFrame(rows)
    df.to_csv(
        outdir / "dataset3_vacancy_per_job.csv",
        index=False,
    )

    summary = df.groupby(["dataset", "method"])[
        [f"ndcg@{METRIC_K}", "seconds"]
    ].mean().reset_index()

    summary["vacancies_evaluated"] = min(len(vacancies), jobs_limit)
    summary["annotated_resumes_per_vacancy"] = n_annotated
    summary["annotation_method"] = (
        "Per vacancy, resume relevance = mean(6 - annotator rank); "
        "rank 1=best, rank 5=worst; duplicate ranks preserved; nDCG@5 only"
    )

    summary.to_csv(
        outdir / "dataset3_vacancy_summary.csv",
        index=False,
    )

    print(
        "\nDataset 3 summary (human-rank-derived graded relevance):\n",
        summary.to_string(index=False),
    )
    print(
        "Note: human rankings are converted to graded relevance as "
        "documented; duplicate ranks are preserved."
    )


def run_master(root: Path, model, outdir: Path, query: str):
    path = root / "datasets" / "master_resumes.jsonl"
    resumes = read_jsonl(path)

    ids = [
        str(r.get("id") or r.get("resume_id") or i)
        for i, r in enumerate(resumes)
    ]
    texts = [master_resume_text(r) for r in resumes]

    print(
        f"\n[Dataset 1] Encoding {len(resumes)} resumes "
        "(retrieval-only; no labels found)..."
    )
    index = build_index(texts, model)
    results = retrieve(
        index, model, query, ids, min(RETRIEVE_K, len(ids))
    )

    output = []
    for rid, rank, score in results:
        idx = ids.index(rid)
        record = resumes[idx]
        info = (
            record.get("personal_info", {})
            if isinstance(record.get("personal_info"), dict) else {}
        )

        output.append({
            "rank": rank,
            "resume_id": rid,
            "similarity": score,
            "name": info.get("name", ""),
            "summary": info.get("summary", ""),
            "skills": clean(record.get("skills", ""))[:500],
        })

    pd.DataFrame(output).to_csv(
        outdir / "dataset1_master_resumes_top100.csv",
        index=False,
    )
    pd.DataFrame([{
        "dataset": "master_resumes",
        "resume_count": len(resumes),
        "query": query,
        "evaluation": (
            "retrieval-only; no ground-truth labels identified"
        ),
    }]).to_csv(
        outdir / "dataset1_master_resumes_note.csv",
        index=False,
    )

    print(f"Saved retrieval-only top results for query: {query}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parents[1]),
        help="Project root folder",
    )
    parser.add_argument(
        "--jobs",
        type=int,
        default=20,
        help="Number of synthetic jobs to sample (default 20)",
    )
    parser.add_argument(
        "--vacancies",
        type=int,
        default=5,
        help="Number of vacancy jobs to evaluate (default 5)",
    )
    parser.add_argument(
        "--master-query",
        default=(
            "Frontend Developer with JavaScript, React, HTML, CSS, "
            "REST APIs and responsive web development experience"
        ),
        help="Search query for unlabeled master resume dataset",
    )
    parser.add_argument("--skip-synthetic", action="store_true")
    parser.add_argument("--skip-vacancy", action="store_true")
    parser.add_argument("--skip-master", action="store_true")
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Optional separate folder for experiment results",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    outdir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else root / "experiments" / "results"
    )
    outdir.mkdir(parents=True, exist_ok=True)

    decomposer = load_decomposer(root)

    print("Loading embedding model:", EMBED_MODEL)
    model = SentenceTransformer(EMBED_MODEL)

    if not args.skip_master:
        run_master(root, model, outdir, args.master_query)

    if not args.skip_synthetic:
        run_synthetic(
            root, model, decomposer, outdir, args.jobs
        )

    if not args.skip_vacancy:
        run_vacancy(
            root, model, decomposer, outdir, args.vacancies
        )

    print(f"\nFinished. Results saved under: {outdir}")
    print(
        "Reminder: Dataset 1 is retrieval-only; Dataset 3 uses "
        "human-rank-derived graded relevance and nDCG@5."
    )


if __name__ == "__main__":
    main()
