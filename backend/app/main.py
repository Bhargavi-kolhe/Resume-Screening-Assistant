import os

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import jobs, shortlist, upload

load_dotenv()

FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:5173")
FRONTEND_URL_PROD = os.getenv("FRONTEND_URL_PROD")


app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin for origin in [FRONTEND_URL, FRONTEND_URL_PROD] if origin],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(upload.router)
app.include_router(jobs.router)
app.include_router(shortlist.router)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}