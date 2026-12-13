import pytest

from backend.app.agent.analysis.judgment import confidence_level, hiring_outlook, rate_market


@pytest.mark.parametrize(
    "support,coverage,expected",
    [(50, 0.75, "High"), (49, 1.0, "Medium"), (50, 0.74, "Medium"),
     (15, 0.5, "Medium"), (14, 1.0, "Low"), (50, 0.49, "Low"), (0, 0, "Low")],
)
def test_confidence_requires_both_support_and_coverage(support, coverage, expected):
    assert confidence_level(support, coverage) == expected


@pytest.mark.parametrize(
    "recent,employers,named,dated,shortfall,window,rating,provisional",
    [
        (40, 10, 35, 60, False, 30, "Hard to fill", False),
        (10, 5, 8, 60, False, 60, "Favourable", False),
        (10, 5, 8, 60, True, 60, "Competitive", True),
        (10, 5, 8, 60, False, 14, "Competitive", False),
        (20, 5, 20, 60, False, 30, "Competitive", False),
        (8, 3, 7, 14, True, 30, "Competitive", True),
        (10, 3, 4, 60, False, 30, "Competitive", True),
        (0, 0, 0, 0, True, 30, "Competitive", True),
    ],
)
def test_hiring_outlook_uses_observed_competition(
    recent, employers, named, dated, shortfall, window, rating, provisional
):
    state = {
        "stats": {
            "posting_count": 60 if dated else 0,
            "unknown_posting_dates": 60 - dated if dated else 0,
            "posted_last_30_days": recent,
            "employers_last_30_days": employers,
            "named_postings_last_30_days": named,
        },
        "plan": {"days_back": window},
        "insufficient_data": shortfall,
    }
    outlook = hiring_outlook(state)
    assert outlook["rating"] == rating
    assert outlook["provisional"] is provisional
    assert outlook["reason"]


def test_market_ratings_explain_sparse_skills_and_wide_pay():
    result = rate_market({
        "stats": {
            "posting_count": 60,
            "unknown_posting_dates": 5,
            "posted_last_30_days": 25,
            "employers_last_30_days": 1,
            "named_postings_last_30_days": 22,
            "employer_counts": {"Sample Ltd": 48},
            "salary_sample_count": 55,
            "salary_median": 100000,
            "salary_p25": 55000,
            "salary_p75": 155000,
            "skills_analyzed_count": 25,
            "skill_counts": {"SQL": 22},
        },
        "plan": {"target_count": 50, "days_back": 30},
        "postings": [
            {"salary_min": 40000, "salary_max": None, "salary_predicted": None},
            *[{"salary_min": None, "salary_max": None, "salary_predicted": False}] * 59,
        ],
        "insufficient_data": False,
        "assumptions": [],
    })
    assert result["confidence"]["demand"] == "High"
    assert result["confidence"]["compensation"] == "Medium"
    assert result["confidence"]["employer:Sample Ltd"] == "Medium"
    assert result["confidence"]["skill:SQL"] == "Low"
    assert result["confidence_evidence"]["compensation"]["supporting_postings"] == 55
    assert "middle 50%" in result["confidence_evidence"]["compensation"]["reason"]
    assert result["confidence_evidence"]["pay_disclosure"]["supporting_postings"] == 59
    assert "Candidate supply" in result["assumptions"][-1]
