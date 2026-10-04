import os

from langchain_google_genai import ChatGoogleGenerativeAI

from app.core.config import GEMINI_MODEL_NAME


def get_gemini_llm() -> ChatGoogleGenerativeAI:
    api_key = os.getenv("GEMINI_API_KEY")

    if not api_key:
        raise ValueError("GEMINI_API_KEY is not set in the environment.")

    model = os.getenv("GEMINI_MODEL_NAME", GEMINI_MODEL_NAME)
    return ChatGoogleGenerativeAI(
        model=model,
        google_api_key=api_key,
        temperature=0,
        max_retries=5,
    )

