from datetime import UTC, date, datetime
from typing import Literal

from langgraph.types import Send

from ..state import MarketStats, ScoutState
from .demand import demand_stats
from .salary import compensation_stats
from .skills import BATCH_SIZE, skill_stats


def start_analysis(state: ScoutState) -> dict[str, str]:
    return {"analysis_date": datetime.now(UTC).date().isoformat()}


def dispatch_batches(state: ScoutState) -> list[Send] | Literal["merge_analysis"]:
    postings = state["postings"]
    if not postings:
        return "merge_analysis"
    return [
        Send("extract_skills", {"postings": postings[start : start + BATCH_SIZE]})
        for start in range(0, len(postings), BATCH_SIZE)
    ]


def merge_analysis(state: ScoutState) -> dict[str, object]:
    postings = state["postings"]
    batches = state.get("batches", [])
    demand = demand_stats(postings, date.fromisoformat(state["analysis_date"]))
    pay = compensation_stats(postings, state["plan"]["country"])
    skills = skill_stats(postings, batches)
    stats: MarketStats = {**demand, **pay, **skills}
    notes = list(state["assumptions"])
    errors = list(state["errors"])

    if pay["salary_sample_count"] < pay["disclosed_pay_count"]:
        notes.append(
            f"Annualized {pay['salary_sample_count']} of {pay['disclosed_pay_count']} "
            "disclosed salaries with compatible currency, bounds, and pay period."
        )
    requested_currency = state.get("details", {}).get("currency")
    if requested_currency and pay["salary_currency"] and requested_currency.upper() != pay["salary_currency"]:
        notes.append(
            f"Salary statistics use market currency {pay['salary_currency']}. "
            f"The request specified {requested_currency}."
        )
    if skills["skills_analyzed_count"] < len(postings):
        notes.append(f"Skill extraction covered {skills['skills_analyzed_count']} of {len(postings)} postings.")
    for batch in batches:
        if error := batch.get("error"):
            errors.append(f"Skill extraction failed for {len(batch['posting_ids'])} postings ({error}).")

    return {"stats": stats, "assumptions": notes, "errors": errors}
