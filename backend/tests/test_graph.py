from langgraph.types import Command
import pytest

from backend.app.agent.graph import ScoutNodes, open_graph


def make_nodes(results):
    def assess(state):
        vague = state["request"] == "Engineer, Texas" and not state["clarifications"]
        return {"questions": ["Which discipline?"] if vague else []}

    def plan_search(state):
        return {
            "titles": ["Engineer"],
            "location": "Texas",
            "country": "us",
            "days_back": 7,
            "target_count": 2,
        }

    def fetch(state):
        return [{"id": key} for key in results[state["retry_count"]]]

    def filter_postings(state):
        unique = {job["id"]: job for job in state["raw_postings"]}
        return {"postings": list(unique.values())}

    return ScoutNodes(
        assess=assess,
        plan_search=plan_search,
        fetch=fetch,
        filter_postings=filter_postings,
        broaden=lambda state: {**state["plan"], "days_back": state["plan"]["days_back"] + 7},
        analyse=lambda state: {"stats": {"posting_count": len(state["postings"])}},
        write_brief=lambda state: {"brief": {"count": state["stats"]["posting_count"]}},
    )


@pytest.mark.parametrize(
    "results, retries, count, insufficient",
    [
        ([["a", "b"]], 0, 2, False),
        ([["a"], ["b"]], 1, 2, False),
        ([["a", "a"], ["a"], ["b"]], 2, 2, False),
        ([["a"], [], []], 2, 1, True),
        ([[], [], []], 2, 0, True),
    ],
)
def test_clear_request_and_search_routes(results, retries, count, insufficient):
    with open_graph(make_nodes(results), ":memory:") as graph:
        result = graph.invoke(
            {"request": "Civil Engineer, Austin"},
            {"configurable": {"thread_id": "clear"}},
        )
    assert result["clarifications"] == []
    assert result["retry_count"] == retries
    assert result["plan"]["days_back"] == 7 * (retries + 1)
    assert result["insufficient_data"] is insufficient
    assert result["brief"] == {"count": count}


def test_resume_after_restart_and_isolate_threads(tmp_path):
    database = tmp_path / "run.sqlite"
    config = {"configurable": {"thread_id": "paused"}}
    other = {"configurable": {"thread_id": "other"}}
    nodes = make_nodes([["a", "b"]])
    with open_graph(nodes, database) as graph:
        paused = graph.invoke({"request": "Engineer, Texas"}, config)
        assert paused["__interrupt__"][0].value["questions"] == ["Which discipline?"]
        assert "plan" not in paused
        graph.invoke({"request": "Civil Engineer, Austin"}, other)

    with open_graph(nodes, database) as graph:
        incomplete = graph.invoke(Command(resume=[" "]), config)
        assert incomplete["__interrupt__"][0].value["error"]
        result = graph.invoke(Command(resume=["Civil"]), config)
        assert result["request"] == "Engineer, Texas"
        assert result["clarifications"] == [{"question": "Which discipline?", "answer": "Civil"}]
        assert result["brief"] == {"count": 2}
        assert graph.get_state(other).values["clarifications"] == []
        assert graph.get_state(config).next == ()
