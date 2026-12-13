from datetime import date
from itertools import islice

from pydantic import HttpUrl, TypeAdapter, ValidationError

from .analysis.demand import posting_day
from .analysis.salary import disclosure_status_known, pay_bounds
from .brief_schema import (
    Category,
    HiringOutlook,
    Insight,
    MarketBrief,
    Recommendations,
    RunNotes,
    SalaryBand,
    SourcePosting,
)
from .postings import text_key
from .report_render import posting_count, render_markdown
from .state import ScoutState

SOURCE_URL = TypeAdapter(HttpUrl)


def source_url(value: str) -> HttpUrl | None:
    if value:
        try:
            return SOURCE_URL.validate_python(value)
        except ValidationError:
            return None
    return None


def build_brief(state: ScoutState) -> MarketBrief:
    details, plan, stats = state["details"], state["plan"], state["stats"]
    as_of = date.fromisoformat(state["analysis_date"])
    postings = state["postings"]
    sources = [
        SourcePosting(
            id=posting["id"],
            title=posting["title"],
            url=source_url(posting["url"]),
            employer=posting["employer"],
            posted_on=posting_day(posting["posted_at"], as_of),
            pay_disclosed=posting["salary_predicted"] is False and bool(pay_bounds(posting)),
            annual_pay=stats["annual_pay_by_posting"].get(posting["id"]),
        )
        for posting in postings
    ]
    insights: list[Insight] = []

    def record(
        category: Category, key: str, title: str, finding: str,
        metrics: dict[str, int | float | str], posting_ids: list[str],
    ) -> None:
        evidence = state["confidence_evidence"][key]
        insights.append(Insight(
            category=category,
            title=title,
            finding=finding,
            metrics=metrics,
            confidence=state["confidence"][key],
            supporting_postings=evidence["supporting_postings"],
            coverage=evidence["coverage"],
            evidence_reason=evidence["reason"],
            posting_ids=posting_ids,
        ))

    count = stats["posting_count"]
    recent = stats["posted_last_30_days"]
    record(
        "Demand", "demand", "Posting volume",
        f"The search retained {posting_count(count, 'unique')} against a target of {plan['target_count']}.",
        {"postings": count, "target": plan["target_count"]},
        [source.id for source in sources],
    )
    record(
        "Demand", "recency", "Recent postings",
        f"Posting counts were {stats['posted_last_7_days']} in the latest 7 days and {recent} in the latest 30 days.",
        {"latest_7_days": stats["posted_last_7_days"], "latest_30_days": recent},
        [source.id for source in sources if source.posted_on is not None],
    )
    for employer, employer_count in islice(stats["employer_counts"].items(), 5):
        record(
            "Demand", f"employer:{employer}", employer,
            f"{employer} appeared on {posting_count(employer_count, 'retained')}.",
            {"postings": employer_count},
            [source.id for source in sources if text_key(source.employer) == text_key(employer)],
        )

    disclosure_count = stats["disclosed_pay_count"]
    disclosure_rate = stats["pay_disclosure_rate"]
    disclosure = (
        f"{disclosure_count} of {posting_count(count, 'retained')} disclosed structured pay ({disclosure_rate:.1%})."
        if count else "Pay disclosure is unavailable with zero retained postings."
    )
    record(
        "Compensation", "pay_disclosure", "Pay disclosure", disclosure,
        {"disclosed_postings": disclosure_count, "postings": count, **({"rate": disclosure_rate} if count else {})},
        [posting["id"] for posting in postings if disclosure_status_known(posting)],
    )
    lower, upper, median = stats["salary_p25"], stats["salary_p75"], stats["salary_median"]
    currency = stats["salary_currency"]
    pay_count = stats["salary_sample_count"]
    pay_metrics: dict[str, int | float | str] = {"comparable_postings": pay_count}
    band = None
    salary_finding = "Annual salary statistics are unavailable without comparable disclosed pay."
    if lower is not None and upper is not None and median is not None and currency:
        salary_finding = (
            f"Median annual pay was {currency} {median:,.0f}, with the middle 50% between "
            f"{lower:,.0f} and {upper:,.0f} from {posting_count(pay_count, 'comparable')}."
        )
        pay_metrics.update(p25=lower, median=median, p75=upper, currency=currency, period="annual")
        if pay_count >= 3:
            band = SalaryBand(currency=currency, lower=lower, upper=upper)
    record(
        "Compensation", "compensation", "Annual pay", salary_finding,
        pay_metrics, list(stats["annual_pay_by_posting"]),
    )

    top_skills = list(islice(stats["skill_counts"], 5))
    analyzed = stats["skills_analyzed_count"]
    record(
        "Skills", "skills", "Skill extraction coverage",
        f"Skill extraction covered {analyzed} of {posting_count(count, 'retained')}.",
        {"postings_analyzed": analyzed, "postings": count},
        list(dict.fromkeys(
            posting_id for batch in state.get("batches", [])
            for posting_id in batch["skills_by_posting"]
        )),
    )
    for skill in top_skills:
        skill_count = stats["skill_counts"][skill]
        share = stats["skill_percentages"][skill]
        record(
            "Skills", f"skill:{skill}", skill,
            f"{skill} appeared in {skill_count} of {posting_count(analyzed)} with skill extraction ({share:g}%).",
            {"postings": skill_count, "share_percent": share},
            stats["skill_posting_ids"][skill],
        )

    if band is None:
        salary_note = "A suggested band needs at least three comparable disclosed salaries."
    elif state["confidence"]["compensation"] == "Low":
        salary_note = "Use the observed middle 50% as a directional starting point. Salary confidence is Low."
    else:
        salary_note = "The suggested band uses the middle 50% of comparable annual pay."

    leading_skills = top_skills[:3]
    skills_note = None
    if any(state["confidence"][f"skill:{skill}"] == "Low" for skill in leading_skills):
        skills_note = "Confirm Low-confidence skill suggestions against the role requirements."

    role, location = details["role"], details["location"]
    return MarketBrief(
        role=role,
        location=location,
        as_of=as_of,
        summary=[
            f"The search retained {posting_count(count, 'unique')} for {role} in {location}.",
            f"The latest 30 days accounted for {posting_count(recent, 'retained')}.",
            salary_finding,
        ],
        insights=insights,
        recommendations=Recommendations(
            job_title=role,
            salary_band=band,
            salary_note=salary_note,
            leading_skills=leading_skills,
            skills_note=skills_note,
        ),
        hiring_outlook=HiringOutlook.model_validate(state["outlook"]),
        run_notes=RunNotes.model_validate({
            "request": state["request"],
            "clarifications": state["clarifications"],
            "raw_postings": len(state["raw_postings"]),
            "postings_analyzed": count,
            "target_postings": plan["target_count"],
            "search_retries": state["retry_count"],
            "insufficient_data": state["insufficient_data"],
            "collection_interrupted": state.get("collection_interrupted", False),
            "assumptions": state["assumptions"],
            "errors": state["errors"],
        }),
        sources=sources,
    )


def write_brief(state: ScoutState) -> dict[str, object]:
    brief = build_brief(state)
    return {"brief": brief.model_dump(mode="json"), "markdown": render_markdown(brief)}
