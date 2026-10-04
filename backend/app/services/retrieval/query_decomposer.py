from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from app.services.llms.gemini import get_gemini_llm


class QueryDecomposition(BaseModel):
    queries: list[str]


_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
You are an expert technical recruiter.

Convert a job description into 4 to 6 focused semantic search queries.

Each query should target a specific technical competency, experience area,
or domain skill that can be searched independently.

Return only the queries in the required schema.
""",
        ),
        (
            "human",
            "Job description:\n\n{job_description}",
        ),
    ]
)


import logging
import time

logger = logging.getLogger(__name__)


def decompose_job_description(job_description: str) -> list[str]:
    max_retries = 3
    for attempt in range(max_retries):
        try:
            llm = get_gemini_llm()
            structured_llm = llm.with_structured_output(QueryDecomposition)
            chain = _prompt | structured_llm

            result = chain.invoke(
                {
                    "job_description": job_description,
                }
            )

            if isinstance(result, QueryDecomposition):
                return result.queries
            if isinstance(result, dict) and "queries" in result:
                return result["queries"]
            if hasattr(result, "queries"):
                return getattr(result, "queries")

            return [job_description]
        except Exception as exc:
            err_msg = str(exc).lower()
            if ("429" in err_msg or "resource_exhausted" in err_msg or "503" in err_msg or "unavailable" in err_msg) and attempt < max_retries - 1:
                wait_time = (attempt + 1) * 4
                logger.warning(
                    f"Gemini API rate-limited (attempt {attempt + 1}/{max_retries}), waiting {wait_time}s: {exc}"
                )
                time.sleep(wait_time)
                continue

            logger.warning(
                f"Failed to decompose job description via Gemini: {exc}. Falling back to default query."
            )
            return [job_description]

    return [job_description]