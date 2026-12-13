from unittest.mock import Mock

from backend.app.agent.graph import open_graph
from backend.app.agent.postings import filter_postings


def test_filtering_preserves_source_and_handles_missing_data():
    link = "https://www.adzuna.com/details/10?utm_source=example"
    result = filter_postings({
        "request": "Data Analyst, Austin",
        "plan": {"titles": ["Data Analyst"]},
        "raw_postings": [
            {
                "id": 10,
                "title": "  Senior <b>Data Analyst</b> ",
                "description": "<p>SQL &amp; Python</p> &lt;strong&gt;required&lt;/strong&gt;",
                "location": {"display_name": " Austin,   Texas "},
                "company": {"display_name": " Example Inc. "},
                "redirect_url": link,
                "salary_min": "NaN",
                "salary_is_predicted": "0",
            },
            {"id": "10", "title": "Data Analyst"},
            {"id": "11", "title": "Data Analyst", "redirect_url": link + "&utm_medium=api"},
            {"id": "12", "title": "Software Engineer with Data Analytics experience"},
            {"title": "Data Analyst"},
            {
                "title": "Data Analyst",
                "redirect_url": "https://example.com/jobs?id=45",
                "salary_max": "85000",
                "salary_is_predicted": 1,
            },
        ],
    })
    first, second = result["postings"]
    assert first == {
        "id": "10",
        "title": "Senior Data Analyst",
        "description": "SQL & Python required",
        "employer": "Example Inc.",
        "location": "Austin, Texas",
        "url": link,
        "posted_at": "",
        "salary_min": None,
        "salary_max": None,
        "currency": None,
        "pay_period": None,
        "salary_predicted": False,
    }
    assert second["id"].startswith("url:")
    assert second["salary_max"] == 85000
    assert second["salary_predicted"] is True
    assert result["filter_counts"] == {
        "unusable": 1, "unrelated": 1, "duplicate": 2, "missing_salary": 1
    }


def test_live_search_graph_stops_after_two_retries_and_records_shortfall(monkeypatch):
    plan = {
        "titles": ["Data Analyst"],
        "location": "Austin",
        "country": "us",
        "days_back": 15,
        "target_count": 2,
        "radius_km": 10,
        "fixed_radius": True,
    }
    eligible = {"id": "one", "title": "Data Analyst"}
    fetch = Mock(side_effect=[
        [{"id": "irrelevant", "title": "Software Engineer"}],
        [eligible, eligible],
        [],
    ])
    monkeypatch.setattr("backend.app.agent.graph.assess_request", lambda state: {"questions": []})
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: plan)
    monkeypatch.setattr("backend.app.agent.graph.fetch_postings", fetch)

    with open_graph(database=":memory:", search=True) as graph:
        result = graph.invoke(
            {"request": "Data Analyst, Austin"},
            {"configurable": {"thread_id": "sparse"}},
        )

    attempts = [call.args[0]["plan"] for call in fetch.call_args_list]
    assert [attempt["days_back"] for attempt in attempts] == [15, 30, 60]
    assert {attempt["radius_km"] for attempt in attempts} == {10}
    assert {attempt["target_count"] for attempt in attempts} == {2}
    assert result["retry_count"] == 2
    assert result["insufficient_data"] is True
    assert [posting["id"] for posting in result["postings"]] == ["one"]
    assert result["assumptions"][-1] == "Found 1 eligible postings against a target of 2 after 2 retries."
