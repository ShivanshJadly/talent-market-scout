"""Verify each configured provider with a small live request."""

import logging

import httpx

from .clients import gemini, search_jobs
from .config import MissingSetting

logger = logging.getLogger(__name__)


def check_gemini() -> str:
    reply = gemini().invoke("Reply with only OK.")
    if not reply.text.strip():
        raise ValueError("Empty model response")
    return "received model response"


def check_adzuna() -> str:
    jobs = search_jobs("gb", "developer", "London", page_size=1)
    return f"received {len(jobs)} posting(s)"


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    # Adzuna authenticates via query parameters. Never log request URLs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logger.setLevel(logging.INFO)
    failed = False
    for provider, check in [("Gemini", check_gemini), ("Adzuna", check_adzuna)]:
        try:
            result = check()
        except MissingSetting as error:
            logger.warning("%s skipped. %s", provider, error)
        except httpx.HTTPStatusError as error:
            logger.error("%s returned HTTP %s", provider, error.response.status_code)
        except Exception as error:
            logger.error("%s failed (%s)", provider, type(error).__name__)
        else:
            logger.info("%s passed. %s", provider, result)
            continue
        failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
