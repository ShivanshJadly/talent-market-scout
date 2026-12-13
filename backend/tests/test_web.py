import time
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app.agent.analysis.skills import PostingSkills, SkillExtraction
from backend.app.agent.brief_schema import MarketBrief
from backend.app.web import create_app


def wait_for(client, run_id, status):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        assert response.status_code == 200
        run = response.json()
        if run["status"] == status:
            return run
        assert run["status"] != "failed", run
        time.sleep(0.02)
    raise AssertionError(f"Run did not reach {status}: {run}")


def test_web_run_clarifies_reviews_and_downloads(monkeypatch, tmp_path):
    def assess(state):
        if not state["clarifications"]:
            return {"questions": ["What engineering discipline?"]}
        return {"details": {"role": "Civil Engineer", "location": "Texas"}, "questions": []}

    plan = {
        "titles": ["Civil Engineer"],
        "country": "us",
        "location": "Texas",
        "days_back": 30,
        "target_count": 1,
        "radius_km": None,
    }
    fetch = Mock(return_value=[{
        "id": "source-1", "title": "Civil Engineer", "description": "AutoCAD required",
        "redirect_url": "https://example.com/jobs/source-1",
    }])
    client_model = Mock()
    client_model.with_structured_output.return_value.invoke.return_value = SkillExtraction(
        postings=[PostingSkills(index=0, skills=["AutoCAD"])]
    )
    monkeypatch.setattr("backend.app.agent.graph.assess_request", assess)
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: plan)
    monkeypatch.setattr("backend.app.agent.graph.fetch_postings", fetch)
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: client_model)

    with TestClient(create_app(tmp_path / "web.sqlite")) as client:
        response = client.post("/api/runs", json={"request": "Engineer, Texas", "review_plan": True})
        assert response.status_code == 202
        run_id = response.json()["id"]
        resume = f"/api/runs/{run_id}/resume"
        clarification = wait_for(client, run_id, "waiting")
        assert clarification["pending"]["questions"] == ["What engineering discipline?"]
        assert client.post(resume, json={"answers": []}).status_code == 422
        assert client.get(f"/api/runs/{run_id}/brief/json").status_code == 409
        assert client.post(resume, json={"answers": ["Civil engineering"]}).status_code == 202
        approval = wait_for(client, run_id, "waiting")
        assert approval["stage"] == "review_search_plan"
        assert approval["pending"]["plan"]["days_back"] == 30
        assert not fetch.called
        approved = {**plan, "days_back": 14, "location": "Austin"}
        assert client.post(resume, json={"plan": approved}).status_code == 202
        completed = wait_for(client, run_id, "complete")
        assert completed["retained_count"] == 1
        assert completed["plan"]["days_back"] == 14
        assert completed["plan"]["fixed_days_back"] is True
        assert fetch.call_args.args[0]["plan"]["location"] == "Austin"
        response = client.get(f"/api/runs/{run_id}/brief/json")
        brief = MarketBrief.model_validate_json(response.text)
        assert brief.recommendations.leading_skills == ["AutoCAD"]
        assert brief.run_notes.clarifications[0].answer == "Civil engineering"
        assert client.get(f"/api/runs/{run_id}/brief/md").text.startswith("# Civil Engineer in Austin (US)")
