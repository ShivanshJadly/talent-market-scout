import json
from unittest.mock import Mock, call

from langchain_core.messages import AIMessage

from backend.app.agent.graph import open_graph
from backend.app.agent.search import PlannedSearch


def test_live_search_graph_uses_gemini_calls_and_paginates(monkeypatch):
    def select_title(title, call_id):
        return AIMessage(
            content="",
            tool_calls=[{"id": call_id, "name": "search_adzuna", "args": {"title": title}}],
        )

    def job(job_id):
        return {
            "id": job_id,
            "title": "Data Analyst",
            "redirect_url": f"https://example.com/jobs/{job_id}",
        }

    client = Mock()
    client.with_structured_output.return_value.invoke.return_value = PlannedSearch(
        titles=["Data Analyst", "Reporting Analyst", "data analyst"],
        location="Bangalore",
        country="in",
        days_back=30,
        target_count=3,
        radius_km=25,
    )
    tool_model = client.bind_tools.return_value
    tool_model.invoke.side_effect = [
        AIMessage(content="I would search for reporting analysts first."),
        select_title("Software Engineer", "outside_plan"),
        select_title("Reporting Analyst", "reporting"),
        select_title("Data Analyst", "data"),
    ]
    search_jobs = Mock(side_effect=[[job("a"), job("b")], [job("b")], [job("b"), job("c")]])
    monkeypatch.setattr("backend.app.agent.search.gemini", lambda: client)
    monkeypatch.setattr("backend.app.agent.search.search_jobs", search_jobs)
    monkeypatch.setattr("backend.app.agent.search.PAGE_SIZE", 2)
    monkeypatch.setattr(
        "backend.app.agent.graph.assess_request",
        lambda state: {"details": {"role": "Data Analyst", "location": "Bangalore"}, "questions": []},
    )

    with open_graph(database=":memory:", search=True) as graph:
        result = graph.invoke(
            {"request": "Data Analyst, Bangalore"},
            {"configurable": {"thread_id": "search"}},
        )

    client.with_structured_output.assert_called_once_with(PlannedSearch, method="json_schema")
    assert client.bind_tools.call_args.kwargs["tool_choice"] == "search_adzuna"
    assert tool_model.invoke.call_count == 4
    assert result["plan"]["titles"] == ["Data Analyst", "Reporting Analyst"]
    assert search_jobs.call_args_list == [
        call("in", "Reporting Analyst", "Bangalore", 1, 2, days_back=30, radius_km=25),
        call("in", "Reporting Analyst", "Bangalore", 2, 2, days_back=30, radius_km=25),
        call("in", "Data Analyst", "Bangalore", 1, 2, days_back=30, radius_km=25),
    ]
    assert [posting["id"] for posting in result["raw_postings"]] == ["a", "b", "b", "b", "c"]
    assert [posting["id"] for posting in result["postings"]] == ["a", "b", "c"]
    assert result["retry_count"] == 0
    assert result["raw_postings"][-1]["redirect_url"] == "https://example.com/jobs/c"
    feedback = json.loads(tool_model.invoke.call_args.args[0][-1].content)
    assert feedback["unique_ids"] == 2
    assert feedback["remaining"] == ["Data Analyst"]
