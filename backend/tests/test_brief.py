import json
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.app.agent.analysis.skills import PostingSkills, SkillExtraction
from backend.app.agent.brief_schema import MarketBrief
from backend.app.agent.graph import open_graph
from backend.app.agent.intake_cli import main


@pytest.mark.parametrize("count", [0, 3])
def test_brief_graph_and_exports(monkeypatch, tmp_path, count):
    jobs = [
        {
            "id": str(index),
            "title": "Data Analyst",
            "description": "Required experience with SQL.",
            "company": {"display_name": "Example & Co"},
            "created": "2026-01-01T09:00:00Z",
            "redirect_url": f"https://example.com/jobs/{index}",
            "salary_min": 50000 + 10000 * index,
            "salary_period": "annual",
            "salary_is_predicted": 0,
        }
        for index in range(count)
    ]
    plan = {
        "titles": ["Data Analyst"],
        "location": "London",
        "country": "gb",
        "days_back": 30,
        "target_count": max(count, 1),
    }
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = SkillExtraction(
        postings=[PostingSkills(index=index, skills=["SQL"]) for index in range(count)]
    )
    monkeypatch.setattr("backend.app.agent.graph.assess_request", lambda state: {
        "details": {"role": "Data Analyst", "location": "London <script>alert(1)</script>"},
        "questions": [],
    })
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: plan)
    monkeypatch.setattr("backend.app.agent.graph.fetch_postings", lambda state: jobs)
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: model)

    database = tmp_path / "brief.sqlite"
    output = tmp_path / "reports"
    thread = uuid4().hex
    with open_graph(database=database, brief=True) as graph:
        result = graph.invoke(
            {"request": "Data Analyst, London"},
            {"configurable": {"thread_id": thread}},
        )
    assert result["brief"]["run_notes"]["postings_analyzed"] == count
    assert len(result["brief"]["summary"]) == 3

    monkeypatch.setattr("sys.argv", [
        "intake_cli", "--brief", "--db", str(database), "--output-dir", str(output), "resume", thread
    ])
    assert main() == 0
    report = output / thread
    payload = (report / "brief.json").read_text(encoding="utf-8")
    brief = MarketBrief.model_validate_json(payload)
    assert brief.model_dump(mode="json") == result["brief"]
    markdown = (report / "brief.md").read_text(encoding="utf-8")
    html = (report / "brief.html").read_text(encoding="utf-8")
    assert markdown == result["markdown"]
    assert "<script>" not in html and "<script>" not in markdown
    assert "&lt;script&gt;" in html and "&lt;script&gt;" in markdown
    assert 'href="brief.json" download' in html
    assert set(path.name for path in report.iterdir()) == {"brief.json", "brief.md", "brief.html"}

    if count:
        assert brief.recommendations.salary_band.lower == 55000
        assert brief.recommendations.salary_band.upper == 65000
        assert brief.recommendations.leading_skills == ["SQL"]
        assert "<details>" in html
        assert "https://example.com/jobs/0" in html and "https://example.com/jobs/0" in markdown
        model.with_structured_output.assert_called_once()
        edited = json.loads(payload)
        edited["insights"][0]["posting_ids"][0] = "not-in-the-source-list"
        with pytest.raises(ValidationError, match="reference a source"):
            MarketBrief.model_validate(edited)
    else:
        assert brief.recommendations.salary_band is None
        assert brief.recommendations.leading_skills == []
        assert brief.run_notes.insufficient_data is True
        model.with_structured_output.assert_not_called()
