import httpx
from langchain_google_genai import ChatGoogleGenerativeAI

from .config import required


def gemini() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        api_key=required("GEMINI_API_KEY"),
        model=required("GEMINI_MODEL"),
        temperature=0,
        timeout=30,
        max_retries=1,
    )


def search_jobs(country: str, role: str, location: str, page: int = 1,
                page_size: int = 20) -> list[dict]:
    response = httpx.get(
        f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}",
        params={
            "app_id": required("ADZUNA_APP_ID"),
            "app_key": required("ADZUNA_APP_KEY"),
            "what": role,
            "where": location,
            "results_per_page": page_size,
        },
        timeout=15,
    )
    response.raise_for_status()
    jobs = response.json()["results"]
    if not isinstance(jobs, list) or not all(isinstance(job, dict) for job in jobs):
        raise ValueError("Unexpected Adzuna results")
    return jobs
