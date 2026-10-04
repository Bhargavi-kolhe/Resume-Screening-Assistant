from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from app.services.llms.gemini import get_gemini_llm


class CandidateEvaluation(BaseModel):
    overall_score: int
    technical_match: int
    experience_match: int
    skill_coverage: int
    strengths: list[str]
    gaps: list[str]
    recommendation: str
    reasoning: str


_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
You are an expert technical recruiter.

Evaluate the candidate strictly using the provided resume evidence.

Score the candidate objectively against the job description.

Return valid structured output.
""",
        ),
        (
            "human",
            """
Job description:
{job_description}

Resume evidence:
{resume_evidence}
""",
        ),
    ]
)


import logging
import time

logger = logging.getLogger(__name__)


def evaluate_candidate(
    job_description: str,
    supporting_chunks: list[dict],
):
    llm = get_gemini_llm()

    structured_llm = llm.with_structured_output(
        CandidateEvaluation
    )

    evidence = "\n\n".join(
        chunk["chunk_text"]
        for chunk in supporting_chunks
    )

    chain = _prompt | structured_llm

    max_retries = 3
    for attempt in range(max_retries):
        try:
            result = chain.invoke(
                {
                    "job_description": job_description,
                    "resume_evidence": evidence,
                }
            )
            return result.model_dump()
        except Exception as exc:
            err_msg = str(exc).lower()
            if ("429" in err_msg or "resource_exhausted" in err_msg or "503" in err_msg or "unavailable" in err_msg) and attempt < max_retries - 1:
                wait_time = (attempt + 1) * 4
                logger.warning(
                    f"Gemini API rate-limited during candidate evaluation (attempt {attempt + 1}/{max_retries}), waiting {wait_time}s: {exc}"
                )
                time.sleep(wait_time)
                continue
            raise