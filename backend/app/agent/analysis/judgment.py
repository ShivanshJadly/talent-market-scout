from ..state import Confidence, ConfidenceEvidence, HiringOutlook, ScoutState


def fraction(count: int, total: int) -> float:
    return count / total if total else 0.0


def confidence_level(support: int, coverage: float) -> Confidence:
    if support >= 50 and coverage >= 0.75:
        return "High"
    if support >= 15 and coverage >= 0.50:
        return "Medium"
    return "Low"


def hiring_outlook(state: ScoutState) -> HiringOutlook:
    stats = state["stats"]
    size = stats["posting_count"]
    dated = size - stats["unknown_posting_dates"]
    recent = stats["posted_last_30_days"]
    employers = stats["employers_last_30_days"]
    named = stats["named_postings_last_30_days"]
    date_coverage = fraction(dated, size)
    names_coverage = fraction(named, recent) if recent else 1.0
    if dated < 15 or date_coverage < 0.5 or names_coverage < 0.5:
        return {
            "rating": "Competitive",
            "reason": (
                f"Limited evidence gives a provisional outlook, with {dated} of {size} postings dated "
                f"and {named} of {recent} recent postings naming an employer."
            ),
            "provisional": True,
        }

    activity = f"{recent} recent postings and {employers} named employers"
    if recent >= 40 and employers >= 10:
        return {
            "rating": "Hard to fill",
            "reason": f"The sample shows high observed competition with {activity} in the latest 30 days.",
            "provisional": False,
        }
    if (
        recent <= 10 and employers <= 5 and state["plan"]["days_back"] >= 30
        and not state["insufficient_data"]
        and date_coverage >= 0.75 and names_coverage >= 0.75
    ):
        return {
            "rating": "Favourable",
            "reason": f"The sample shows light observed competition with {activity} in the latest 30 days.",
            "provisional": False,
        }
    return {
        "rating": "Competitive",
        "reason": f"The sample shows {activity} in the latest 30 days.",
        "provisional": state["insufficient_data"],
    }


def rate_market(state: ScoutState) -> dict[str, object]:
    stats = state["stats"]
    size = stats["posting_count"]
    target = state["plan"]["target_count"]
    dated = size - stats["unknown_posting_dates"]
    named = sum(stats["employer_counts"].values())
    unknown_pay_status = sum(
        posting["salary_predicted"] is None
        and (posting["salary_min"] is not None or posting["salary_max"] is not None)
        for posting in state["postings"]
    )
    comparable_pay = stats["salary_sample_count"]
    analyzed = stats["skills_analyzed_count"]
    skill_coverage = fraction(analyzed, size)
    confidence: dict[str, Confidence] = {}
    evidence: dict[str, ConfidenceEvidence] = {}

    def rate(key: str, support: int, coverage: float, reason: str) -> None:
        confidence[key] = confidence_level(support, coverage)
        evidence[key] = {"supporting_postings": support, "coverage": coverage, "reason": reason}

    rate("demand", size, min(fraction(size, target), 1.0), f"Retained postings against a target of {target}.")
    rate("recency", dated, fraction(dated, size), "Postings with a usable date.")
    employer_coverage = fraction(named, size)
    rate("employers", named, employer_coverage, "Postings with a named employer.")
    for employer, count in stats["employer_counts"].items():
        rate(f"employer:{employer}", count, employer_coverage, "Postings from this named employer.")
    rate(
        "pay_disclosure",
        size - unknown_pay_status,
        fraction(size - unknown_pay_status, size),
        "Postings that can be classified for structured pay disclosure.",
    )
    rate(
        "compensation",
        comparable_pay,
        fraction(comparable_pay, size),
        "Postings with disclosed pay and comparable currency, bounds, and period.",
    )
    midpoint, low, high = stats["salary_median"], stats["salary_p25"], stats["salary_p75"]
    if midpoint is not None and low is not None and high is not None and high - low > midpoint / 2:
        original = confidence["compensation"]
        confidence["compensation"] = "Medium" if original == "High" else "Low"
        evidence["compensation"]["reason"] += " The middle 50% spans over half the median."

    rate("skills", analyzed, skill_coverage, "Postings with a completed skill extraction.")
    for skill, count in stats["skill_counts"].items():
        rate(f"skill:{skill}", count, skill_coverage, "Postings that mention this skill.")

    notes = [
        *state["assumptions"],
        "Hiring outlook uses posting activity as a competition proxy. "
        "Candidate supply and time-to-hire require separate evidence.",
    ]
    return {
        "confidence": confidence,
        "confidence_evidence": evidence,
        "outlook": hiring_outlook(state),
        "assumptions": notes,
    }
