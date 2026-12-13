from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from os import getenv
from time import sleep
from typing import TypeVar

import httpx
from langchain_core.exceptions import (
    ModelAPIError, ModelConnectionError, ModelNotFoundError, ModelRateLimitError,
    ModelTimeoutError, OutputParserException,
)
from langchain_core.messages import HumanMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from .config import required

Schema = TypeVar("Schema", bound=BaseModel)
ADZUNA_RETRIES = 2
MAX_RETRY_WAIT = 8
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}
FALLBACK_ERRORS = (
    OutputParserException, ValidationError, ModelAPIError, ModelConnectionError,
    ModelNotFoundError, ModelRateLimitError, ModelTimeoutError,
)


def gemini(model: str | None = None) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        api_key=required("GEMINI_API_KEY"),
        model=model or required("GEMINI_MODEL"),
        temperature=0,
        timeout=30,
        max_retries=1,
    )


def invoke_structured(model, schema: type[Schema], messages: list) -> Schema:
    """Retry malformed output, then try the configured alternative when available."""
    try:
        try:
            return schema.model_validate(model.invoke(messages))
        except (OutputParserException, ValidationError):
            correction = HumanMessage("Return a complete response matching the required schema.")
            return schema.model_validate(model.invoke([*messages, correction]))
    except FALLBACK_ERRORS:
        alternate = getenv("GEMINI_FALLBACK_MODEL", "").strip()
        if not alternate or alternate == getenv("GEMINI_MODEL", "").strip():
            raise
        fallback = gemini(alternate).with_structured_output(schema, method="json_schema")
        return schema.model_validate(fallback.invoke(messages))


def retry_delay(header: str | None, backoff: float) -> float:
    if header is None:
        return backoff
    if header.isascii() and header.isdecimal():
        return max(backoff, float(header))
    try:
        deadline = parsedate_to_datetime(header)
    except (TypeError, ValueError, OverflowError):
        return backoff
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return max(backoff, (deadline - datetime.now(UTC)).total_seconds())


def get_adzuna_page(url: str, params: dict) -> httpx.Response:
    for attempt in range(ADZUNA_RETRIES + 1):
        delay = 0.5 * 2 ** attempt
        try:
            response = httpx.get(url, params=params, timeout=15)
            response.raise_for_status()
            return response
        except httpx.TransportError:
            if attempt == ADZUNA_RETRIES:
                raise
        except httpx.HTTPStatusError as error:
            if attempt == ADZUNA_RETRIES or error.response.status_code not in RETRYABLE_HTTP:
                raise
            delay = retry_delay(error.response.headers.get("Retry-After"), delay)
            if delay > MAX_RETRY_WAIT:
                raise
        sleep(delay)


def search_jobs(
    country: str,
    role: str,
    location: str,
    page: int = 1,
    page_size: int = 20,
    *,
    days_back: int | None = None,
    radius_km: int | None = None,
) -> list[dict]:
    params = {
        "app_id": required("ADZUNA_APP_ID"),
        "app_key": required("ADZUNA_APP_KEY"),
        "what": role,
        "where": location,
        "results_per_page": page_size,
    }
    if days_back is not None:
        params["max_days_old"] = days_back
    if radius_km is not None:
        params["distance"] = radius_km
    response = get_adzuna_page(f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}", params)
    payload = response.json()
    jobs = payload.get("results") if isinstance(payload, dict) else None
    if not isinstance(jobs, list) or not all(isinstance(job, dict) for job in jobs):
        raise ValueError("Unexpected Adzuna results")
    return jobs
