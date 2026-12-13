import json
from datetime import date
from unittest.mock import Mock

from langchain_core.exceptions import OutputParserException

from backend.app.agent.analysis.demand import demand_stats
from backend.app.agent.analysis.salary import compensation_stats
from backend.app.agent.analysis.skills import BATCH_SIZE, PostingSkills, SkillExtraction
from backend.app.agent.graph import open_graph
from backend.app.agent.state import Posting


def posting(posting_id: str, **updates) -> Posting:
    return {
        "id": posting_id,
        "title": "Data Analyst",
        "description": "",
        "employer": "",
        "location": "London",
        "url": f"https://example.com/{posting_id}",
        "posted_at": "",
        "salary_min": None,
        "salary_max": None,
        "currency": None,
        "pay_period": None,
        "salary_predicted": False,
        **updates,
    }


def test_demand_counts_valid_dates_and_ranks_employers():
    stats = demand_stats(
        [
            posting("recent", employer="Sample Ltd", posted_at="2026-12-08T23:30:00-02:00"),
            posting("month", employer="SAMPLE LTD", posted_at="2026-11-23"),
            posting("older", employer="Alpha Ltd", posted_at="2026-11-10"),
            posting("unknown", posted_at="unknown"),
            posting("future", posted_at="2026-12-20"),
        ],
        date(2026, 12, 13),
    )
    assert stats == {
        "posting_count": 5,
        "employer_counts": {"Sample Ltd": 2, "Alpha Ltd": 1},
        "posted_last_7_days": 1,
        "posted_last_30_days": 2,
        "named_postings_last_30_days": 2,
        "employers_last_30_days": 1,
        "unknown_posting_dates": 2,
        "oldest_posted_at": "2026-11-10",
        "newest_posted_at": "2026-12-09",
    }


def test_salary_uses_disclosed_comparable_pay_and_annualizes_periods():
    stats = compensation_stats(
        [
            posting("hourly", salary_min=25, pay_period="hourly"),
            posting("annual", salary_min=60000, salary_max=80000, pay_period="annual"),
            posting("monthly", salary_min=5000, description="Salary £5,000 per month."),
            posting("estimate", salary_min=90000, pay_period="annual", salary_predicted=True),
            posting("unknown_period", salary_min=50000, description="Flexible hours."),
            posting("foreign_currency", salary_min=55000, pay_period="annual", currency="USD"),
            posting("reversed", salary_min=80000, salary_max=60000, pay_period="annual"),
        ],
        "gb",
    )
    assert stats["annual_pay_by_posting"] == {"hourly": 52000, "annual": 70000, "monthly": 60000}
    assert stats["disclosed_pay_count"] == 6
    assert stats["pay_disclosure_rate"] == 6 / 7
    assert stats["salary_sample_count"] == 3
    assert stats["salary_currency"] == "GBP"
    assert stats["salary_period"] == "annual"
    assert (stats["salary_p25"], stats["salary_median"], stats["salary_p75"]) == (56000, 60000, 65000)


def run_analysis(monkeypatch, jobs):
    plan = {
        "titles": ["Data Analyst"],
        "location": "London",
        "country": "gb",
        "days_back": 30,
        "target_count": max(len(jobs), 1),
    }
    monkeypatch.setattr("backend.app.agent.graph.assess_request", lambda state: {"questions": []})
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: plan)
    monkeypatch.setattr("backend.app.agent.graph.fetch_postings", lambda state: jobs)
    with open_graph(database=":memory:", analyse=True) as graph:
        return graph.invoke(
            {"request": "Data Analyst, London"},
            {"configurable": {"thread_id": "metrics"}},
        )


def test_analysis_fans_out_and_merges_more_than_200_postings(monkeypatch):
    def extract(messages):
        excerpts = json.loads(messages[1].content)
        return SkillExtraction(postings=[
            PostingSkills(
                index=excerpt["index"],
                skills=[*excerpt["description"].split(", "), "Excel"],
            )
            for excerpt in excerpts
        ])

    client = Mock()
    model = client.with_structured_output.return_value
    model.invoke.side_effect = extract
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: client)
    count = 205
    jobs = [
        {
            "id": str(index),
            "title": "Data Analyst",
            "description": "Postgres, PostgreSQL, SQL" if index % 2 == 0 else "PostgreSQL, SQL",
        }
        for index in range(count)
    ]

    result = run_analysis(monkeypatch, jobs)
    assert model.invoke.call_count == (count + BATCH_SIZE - 1) // BATCH_SIZE
    assert max(len(batch["posting_ids"]) for batch in result["batches"]) == BATCH_SIZE
    assert result["stats"]["skills_analyzed_count"] == count
    assert result["stats"]["skill_counts"] == {"PostgreSQL": count, "SQL": count}
    assert result["stats"]["skill_percentages"]["PostgreSQL"] == 100
    assert len(result["stats"]["skill_posting_ids"]["PostgreSQL"]) == count
    assert result["confidence"]["skill:PostgreSQL"] == "High"
    assert result["outlook"]["rating"] == "Competitive"
    assert result["outlook"]["provisional"] is True
    assert not result["errors"]


def test_analysis_keeps_demand_if_skills_fail_and_skips_model_for_empty_search(monkeypatch):
    monkeypatch.delenv("GEMINI_FALLBACK_MODEL", raising=False)
    client = Mock()
    model = client.with_structured_output.return_value
    model.invoke.side_effect = OutputParserException("Invalid structured output")
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: client)

    failed_skills = run_analysis(monkeypatch, [{"id": "one", "title": "Data Analyst"}])
    assert failed_skills["stats"]["posting_count"] == 1
    assert failed_skills["stats"]["skills_analyzed_count"] == 0
    assert failed_skills["errors"] == ["Skill extraction failed for 1 postings (OutputParserException)."]

    empty = run_analysis(monkeypatch, [])
    assert empty["stats"]["posting_count"] == 0
    assert empty["stats"]["salary_median"] is None
    assert empty["stats"]["skill_counts"] == {}
    assert model.invoke.call_count == 2
