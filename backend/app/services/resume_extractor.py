from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from app.services.llms.gemini import get_gemini_llm


class ResumeMetadata(BaseModel):
    candidate_name: str | None = None


_prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """
Extract the candidate's full name from the resume text.

Return only the candidate name.
If the name cannot be determined, return null.
""",
        ),
        (
            "human",
            "Resume text:\n\n{text}",
        ),
    ]
)


def extract_candidate_name(text: str) -> str | None:
    llm = get_gemini_llm()

    structured_llm = llm.with_structured_output(ResumeMetadata)

    chain = _prompt | structured_llm

    result = chain.invoke({"text": text[:8000]})

    return result.candidate_name