import json
from typing import Literal

import httpx
from langchain_core.exceptions import ModelError
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ..clients import gemini, invoke_structured, search_jobs
from ..config import MissingSetting
from .assessment import NonBlank
from .state import ScoutState, SearchPlan

AdzunaCountry = Literal[
    "gb", "us", "at", "au", "be", "br", "ca", "ch", "de", "es",
    "fr", "in", "it", "mx", "nl", "nz", "pl", "sg", "za",
]

PAGE_SIZE = 25
MAX_PAGES_PER_TITLE = 4

PLAN_PROMPT = """Create an Adzuna job-posting search plan from the hiring data.
Choose one to four distinct titles for the same occupation, using common local
synonyms only. Respect an explicit seniority preference when choosing titles.
Preserve the requested geography. Use an Adzuna country code from the schema.
Return null for country if the requested market is unsupported or unknown.
Use a local city name as the location for a city search. Choose a city radius
from 1 to 100 km, defaulting to 25 km. Leave radius null for a region or country.
Use an empty location for a whole-country search.
Use the requested date window and target count when provided, within the schema
bounds. Otherwise use a 30-day window and a target of 50 postings.
Set fixed_days_back or fixed_radius to true when the user gives a date or
distance limit that must be respected or explicitly forbids widening that filter."""


class PlannedSearch(BaseModel):
    titles: list[NonBlank] = Field(min_length=1, max_length=4)
    location: str
    country: AdzunaCountry | None
    days_back: int = Field(ge=1, le=365)
    target_count: int = Field(ge=1, le=300)
    radius_km: int | None = Field(ge=1, le=100)
    fixed_days_back: bool = False
    fixed_radius: bool = False


class ApprovedSearch(PlannedSearch):
    country: AdzunaCountry


class SearchError(RuntimeError):
    """A search failure safe to display without credentials or response bodies."""


class CollectionError(SearchError):
    def __init__(self, message: str, postings: list[dict[str, object]]):
        super().__init__(message)
        self.postings = postings


def plan_search(state: ScoutState) -> SearchPlan:
    context = json.dumps(
        {
            "request": state["request"],
            "details": state["details"],
            "clarifications": state["clarifications"],
        },
        ensure_ascii=False,
    )
    model = gemini().with_structured_output(PlannedSearch, method="json_schema")
    plan = invoke_structured(model, PlannedSearch, [SystemMessage(PLAN_PROMPT), HumanMessage(context)])
    if plan.country is None:
        raise SearchError("Adzuna coverage could not be established for that location.")
    # Keep Gemini's ordering while removing repeated variants.
    titles: dict[str, str] = {}
    for title in plan.titles:
        titles.setdefault(title.casefold(), title)
    return {
        "titles": list(titles.values()),
        "location": plan.location.strip(),
        "country": plan.country,
        "days_back": plan.days_back,
        "target_count": plan.target_count,
        "radius_km": plan.radius_km,
        "fixed_days_back": plan.fixed_days_back,
        "fixed_radius": plan.fixed_radius,
    }


def broaden_search(state: ScoutState) -> SearchPlan:
    plan = state["plan"]
    broader = plan.copy()
    if not plan.get("fixed_days_back"):
        broader["days_back"] = min(365, plan["days_back"] * 2)
    radius = plan.get("radius_km")
    if radius is not None and not plan.get("fixed_radius"):
        broader["radius_km"] = min(100, radius * 2)
    return broader


def fetch_postings(state: ScoutState) -> list[dict[str, object]]:
    plan = state["plan"]
    remaining = {title.casefold(): title for title in plan["titles"]}
    postings: list[dict[str, object]] = []
    prior_ids = {str(job["id"]) for job in state.get("raw_postings", []) if job.get("id")}
    new_ids: set[str] = set()
    page_limit = MAX_PAGES_PER_TITLE + state.get("retry_count", 0) * 2

    @tool
    def search_adzuna(title: str) -> dict:
        """Fetch live Adzuna job postings for one of the planned titles."""
        planned_title = remaining.pop(title.strip().casefold(), None)
        if planned_title is None:
            return {"error": "Select an unused planned title", "remaining": list(remaining.values())}

        count = 0
        for page in range(1, page_limit + 1):
            try:
                jobs = search_jobs(
                    plan["country"], planned_title, plan["location"], page, PAGE_SIZE,
                    days_back=plan["days_back"], radius_km=plan.get("radius_km"),
                )
            except MissingSetting:
                raise
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                message = f"Adzuna returned HTTP {status}."
                if status == 429:
                    message += " Try again after its rate limit resets."
                raise CollectionError(message, postings) from None
            except httpx.RequestError as error:
                raise CollectionError(f"Adzuna request failed ({type(error).__name__}).", postings) from None
            except ValueError:
                raise CollectionError("Adzuna returned an invalid response.", postings) from None

            postings.extend(jobs)
            count += len(jobs)
            # Count new IDs so a broader query can get past results already collected.
            new_ids.update({str(job["id"]) for job in jobs if job.get("id")} - prior_ids)
            if len(jobs) < PAGE_SIZE or len(new_ids) >= plan["target_count"]:
                break

        return {
            "title": planned_title,
            "retrieved": count,
            "unique_ids": len(new_ids),
            "remaining": list(remaining.values()),
        }

    model = gemini().bind_tools([search_adzuna], tool_choice=search_adzuna.name)
    messages = [
        SystemMessage(
            "Use search_adzuna to collect job postings. Choose the most relevant unused "
            "title from the plan or the latest tool result. Copy its spelling exactly. "
            "Call the tool once per turn. The tool handles pagination and location filters."
        ),
        HumanMessage(json.dumps(plan, ensure_ascii=False)),
    ]
    for _ in range(len(remaining) + 2):
        try:
            reply = model.invoke(messages)
        except ModelError:
            if not postings:
                raise
            raise CollectionError("Gemini stopped before finishing search selection.", postings) from None
        calls = getattr(reply, "tool_calls", [])
        if (
            len(calls) != 1 or calls[0]["name"] != search_adzuna.name
            or not calls[0].get("id") or not isinstance(calls[0]["args"].get("title"), str)
        ):
            messages.append(HumanMessage("Return exactly one search_adzuna call with an unused planned title."))
            continue
        call = calls[0]
        result = search_adzuna.invoke(call["args"])
        if not remaining or len(new_ids) >= plan["target_count"]:
            return postings
        messages.extend([reply, ToolMessage(json.dumps(result), tool_call_id=call["id"])])

    raise CollectionError("Gemini could not select the remaining search titles.", postings)
