import uuid
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models.job import Job
from app.models.resume import Resume
from app.services.retrieval.evaluation_service import evaluate_candidate
from app.services.retrieval.query_decomposer import decompose_job_description
from app.services.retrieval.retrieval_service import retrieve_for_queries
from app.services.retrieval.rrf import reciprocal_rank_fusion


def shortlist_candidates(
    db: Session,
    job_id: uuid.UUID,
    top_k: int = 10,
    evaluation_limit: int = 5,
):
    job = db.query(Job).filter(Job.id == job_id).first()

    if not job:
        return None

    queries = decompose_job_description(job.description)

    retrieval_results = retrieve_for_queries(
        queries=queries,
        top_k=top_k,
    )

    fused_chunks = reciprocal_rank_fusion(retrieval_results)

    resume_scores = defaultdict(float)
    resume_chunks = defaultdict(list)

    for chunk in fused_chunks:
        resume_id = chunk["resume_id"]
        resume_scores[resume_id] += chunk["rrf_score"]
        resume_chunks[resume_id].append(chunk)

    ranked_resumes = sorted(
        resume_scores.items(),
        key=lambda x: x[1],
        reverse=True,
    )

    shortlisted = []

    for rank, (resume_id, score) in enumerate(
        ranked_resumes[:evaluation_limit],
        start=1,
    ):
        resume = db.query(Resume).filter(
            Resume.id == uuid.UUID(resume_id)
        ).first()

        if not resume:
            continue

        supporting_chunks = resume_chunks[resume_id][:3]

        evaluation = evaluate_candidate(
            job_description=job.description,
            supporting_chunks=supporting_chunks,
        )

        shortlisted.append(
            {
                "rank": rank,
                "resume_id": resume_id,
                "filename": resume.filename,
                "candidate_name": resume.candidate_name,
                "rrf_score": score,
                "evaluation": evaluation,
                "supporting_chunks": supporting_chunks,
            }
        )

    return {
        "job_id": str(job.id),
        "job_title": job.title,
        "queries": queries,
        "total_candidates": len(shortlisted),
        "candidates": shortlisted,
    }