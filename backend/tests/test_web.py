import time
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.app.agent.analysis.skills import PostingSkills, SkillExtraction
from backend.app.agent.brief_schema import MarketBrief
from backend.app.agent.search import CollectionError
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


def test_web_retry_resumes_failed_fetch_after_server_restart(monkeypatch, tmp_path):
    assess = Mock(return_value={
        "details": {"role": "Data Analyst", "location": "London"},
        "questions": [],
    })
    planner = Mock(return_value={
        "titles": ["Data Analyst"], "location": "London", "country": "gb",
        "days_back": 30, "target_count": 1,
    })
    fetch = Mock(side_effect=[
        CollectionError("Adzuna returned HTTP 503.", []),
        [{"id": "source", "title": "Data Analyst", "description": "SQL skills"}],
    ])
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = SkillExtraction(
        postings=[PostingSkills(index=0, skills=["SQL"])]
    )
    monkeypatch.setattr("backend.app.agent.graph.assess_request", assess)
    monkeypatch.setattr("backend.app.agent.graph.plan_search", planner)
    monkeypatch.setattr("backend.app.agent.graph.fetch_postings", fetch)
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: model)

    database = tmp_path / "web-retry.sqlite"
    with TestClient(create_app(database)) as client:
        run_id = client.post("/api/runs", json={"request": "Data Analyst, London"}).json()["id"]
        failed = wait_for(client, run_id, "failed")
        assert failed["error"] == "Adzuna returned HTTP 503."
        assert failed["stage"] == "fetch"

    with TestClient(create_app(database)) as client:
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "failed"
        assert client.post(f"/api/runs/{run_id}/retry").status_code == 202
        completed = wait_for(client, run_id, "complete")
        assert completed["retained_count"] == 1
        assert client.post(f"/api/runs/{run_id}/retry").status_code == 409

    assess.assert_called_once()
    planner.assert_called_once()
    assert fetch.call_count == 2


def test_preferences_persist_by_browser_and_feed_a_new_run(monkeypatch, tmp_path):
    model = Mock()
    model.with_structured_output.return_value.invoke.return_value = {
        "role": "Data Analyst", "location": "London", "questions": [],
    }
    monkeypatch.setattr("backend.app.agent.assessment.gemini", lambda: model)
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: {
        "titles": ["Data Analyst"], "location": "London", "country": "gb",
        "days_back": 30, "target_count": 1, "radius_km": None,
    })
    path = tmp_path / "preferences.sqlite"
    with TestClient(create_app(path)) as client:
        response = client.put("/api/preferences", json={"currency": "usd", "review_plan": True})
        assert response.status_code == 200
        assert response.json() == {"currency": "USD", "review_plan": True}
        assert "HttpOnly" in response.headers["set-cookie"]
        cookies = client.cookies
    with TestClient(create_app(path), cookies=cookies) as client:
        assert client.get("/api/preferences").json()["currency"] == "USD"
        run_id = client.post("/api/runs", json={"request": "Data Analyst, London"}).json()["id"]
        paused = wait_for(client, run_id, "waiting")
        assert paused["stage"] == "review_search_plan"
        assert paused["details"]["currency"] == "USD"
        override = client.post("/api/runs", json={
            "request": "Data Analyst, London", "currency": "GBP", "review_plan": True,
        }).json()["id"]
        assert wait_for(client, override, "waiting")["details"]["currency"] == "GBP"

    with TestClient(create_app(path)) as other:
        assert other.get("/api/preferences").json() == {"currency": None, "review_plan": False}


def test_hosted_app_requires_configured_access_and_keeps_health_public(monkeypatch, tmp_path):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SCOUT_ACCESS_PASSWORD", raising=False)
    path = tmp_path / "hosted.sqlite"
    with pytest.raises(RuntimeError, match="SCOUT_ACCESS_PASSWORD"):
        create_app(path)

    monkeypatch.setenv("SCOUT_ACCESS_PASSWORD", "fixture-password")
    with TestClient(create_app(path), base_url="https://scout.example") as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/api/preferences").status_code == 401
        assert client.post("/api/runs", json={"request": "Engineer, Texas"}).status_code == 401
        saved = client.put("/api/preferences", auth=("scout", "fixture-password"), json={"currency": "GBP"})
        assert saved.status_code == 200
        assert "Secure" in saved.headers["set-cookie"]
