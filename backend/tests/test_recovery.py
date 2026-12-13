from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock, call

import httpx
import pytest
from langchain_core.exceptions import ModelAuthenticationError, OutputParserException
from langchain_core.messages import AIMessage

from backend.app import clients
from backend.app.agent.analysis.skills import PostingSkills, SkillExtraction
from backend.app.agent.assessment import RequestAssessment, assess_request
from backend.app.agent.graph import open_graph


REQUEST = httpx.Request("GET", "https://example.com/jobs")


def response(status, *, headers=None):
    return httpx.Response(status, headers=headers, json={"results": []}, request=REQUEST)


@pytest.fixture
def provider(monkeypatch):
    get = Mock()
    pause = Mock()
    monkeypatch.setattr(clients.httpx, "get", get)
    monkeypatch.setattr(clients, "sleep", pause)
    monkeypatch.setattr(clients, "required", lambda name: "fixture")
    return get, pause


def test_adzuna_honors_short_retry_after_and_recovers_from_timeout(provider):
    get, pause = provider
    get.side_effect = [
        response(429, headers={"Retry-After": "2"}),
        httpx.ReadTimeout("Request timed out", request=REQUEST),
        response(200),
    ]
    assert clients.search_jobs("gb", "Data Analyst", "London") == []
    assert get.call_count == 3
    assert pause.call_args_list == [call(2), call(1.0)]


@pytest.mark.parametrize(
    "status, headers",
    [
        (400, None),
        (401, None),
        (429, {"Retry-After": "90"}),
        (503, {"Retry-After": format_datetime(datetime.now(UTC) + timedelta(minutes=1), usegmt=True)}),
    ],
)
def test_adzuna_stops_on_permanent_errors_or_long_retry_after(provider, status, headers):
    get, pause = provider
    get.return_value = response(status, headers=headers)
    with pytest.raises(httpx.HTTPStatusError) as caught:
        clients.search_jobs("gb", "Data Analyst", "London")
    assert caught.value.response.status_code == status
    get.assert_called_once()
    pause.assert_not_called()


def test_adzuna_exhausts_bounded_backoff(provider):
    get, pause = provider
    get.return_value = response(503)
    with pytest.raises(httpx.HTTPStatusError):
        clients.search_jobs("gb", "Data Analyst", "London")
    assert get.call_count == 3
    assert pause.call_args_list == [call(0.5), call(1.0)]


def test_assessment_retries_malformed_response_once(monkeypatch):
    client = Mock()
    model = client.with_structured_output.return_value
    model.invoke.side_effect = [
        None,
        {"role": "Data Analyst", "location": "Bangalore", "questions": []},
    ]
    monkeypatch.setattr("backend.app.agent.assessment.gemini", lambda: client)
    assert assess_request({"request": "Data Analyst, Bangalore", "clarifications": []}) == {
        "details": {"role": "Data Analyst", "location": "Bangalore"},
        "questions": [],
    }
    first, retry = [item.args[0] for item in model.invoke.call_args_list]
    assert retry[:-1] == first
    assert len(retry) == 3


def test_fallback_uses_same_schema_after_malformed_primary_output(monkeypatch):
    primary = Mock()
    primary.invoke.side_effect = OutputParserException("invalid")
    replacement = Mock()
    replacement.with_structured_output.return_value.invoke.return_value = {
        "role": "Data Analyst", "location": "Bangalore", "questions": [],
    }
    factory = Mock(return_value=replacement)
    monkeypatch.setenv("GEMINI_MODEL", "primary-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "alternate-model")
    monkeypatch.setattr(clients, "gemini", factory)

    result = clients.invoke_structured(primary, RequestAssessment, [])
    assert result.role == "Data Analyst"
    assert primary.invoke.call_count == 2
    factory.assert_called_once_with("alternate-model")
    replacement.with_structured_output.assert_called_once_with(RequestAssessment, method="json_schema")


def test_fallback_skips_authentication_errors(monkeypatch):
    primary = Mock()
    primary.invoke.side_effect = ModelAuthenticationError("invalid key")
    factory = Mock()
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "alternate-model")
    monkeypatch.setattr(clients, "gemini", factory)
    with pytest.raises(ModelAuthenticationError):
        clients.invoke_structured(primary, RequestAssessment, [])
    factory.assert_not_called()


def test_later_page_failure_keeps_earlier_postings_in_the_brief(monkeypatch):
    plan = {
        "titles": ["Data Analyst"],
        "location": "London",
        "country": "gb",
        "days_back": 30,
        "target_count": 2,
    }
    client = Mock()
    client.bind_tools.return_value.invoke.return_value = AIMessage(
        content="",
        tool_calls=[{"name": "search_adzuna", "args": {"title": "Data Analyst"}, "id": "fetch-1"}],
    )
    client.with_structured_output.return_value.invoke.return_value = SkillExtraction(
        postings=[PostingSkills(index=0, skills=["SQL"])]
    )
    sensitive_request = httpx.Request("GET", "https://example.com/jobs?app_key=secret-fixture")
    mock_fetch = Mock(side_effect=[
        [{"id": "one", "title": "Data Analyst", "description": "SQL required"}],
        httpx.ReadTimeout("Request timed out", request=sensitive_request),
    ])
    monkeypatch.setattr("backend.app.agent.graph.assess_request", lambda state: {
        "details": {"role": "Data Analyst", "location": "London"}, "questions": [],
    })
    monkeypatch.setattr("backend.app.agent.graph.plan_search", lambda state: plan)
    monkeypatch.setattr("backend.app.agent.search.gemini", lambda: client)
    monkeypatch.setattr("backend.app.agent.analysis.skills.gemini", lambda: client)
    monkeypatch.setattr("backend.app.agent.search.search_jobs", mock_fetch)
    monkeypatch.setattr("backend.app.agent.search.PAGE_SIZE", 1)

    with open_graph(database=":memory:", brief=True) as graph:
        result = graph.invoke(
            {"request": "Data Analyst, London"},
            {"configurable": {"thread_id": "partial-page"}},
        )
    brief = result["brief"]
    assert mock_fetch.call_count == 2
    assert result["retry_count"] == 0
    assert brief["run_notes"]["collection_interrupted"] is True
    assert brief["run_notes"]["insufficient_data"] is True
    assert [source["id"] for source in brief["sources"]] == ["one"]
    assert brief["run_notes"]["errors"] == ["Adzuna request failed (ReadTimeout)."]
    assert "secret-fixture" not in result["markdown"]
