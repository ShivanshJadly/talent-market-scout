from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from .analysis.judgment import rate_market
from .analysis.market import dispatch_batches, merge_analysis, start_analysis
from .analysis.skills import extract_skills
from .assessment import assess_request
from .postings import filter_postings
from .report import write_brief
from .routing import MAX_RETRIES, route_request, route_results
from .search import ApprovedSearch, CollectionError, broaden_search, fetch_postings, plan_search
from .state import ScoutInput, ScoutState, SearchPlan

Node = Callable[[ScoutState], dict[str, object]]


@dataclass(frozen=True)
class ScoutNodes:
    """Domain operations supplied when assembling the workflow."""

    assess: Node
    plan_search: Callable[[ScoutState], SearchPlan]
    fetch: Callable[[ScoutState], list[dict[str, object]]]
    filter_postings: Node
    broaden: Callable[[ScoutState], SearchPlan]
    analyse: Node
    write_brief: Node


def intake(state: ScoutInput) -> dict:
    if not state["request"].strip():
        raise ValueError("Hiring request cannot be blank")
    return {
        "clarifications": [],
        "questions": [],
        "raw_postings": [],
        "postings": [],
        "retry_count": 0,
        "collection_interrupted": False,
        "errors": [],
        "assumptions": [],
    }


def clarify(state: ScoutState) -> dict:
    questions = state["questions"]
    if not 1 <= len(questions) <= 3:
        raise ValueError("Expected one to three questions")
    answers = interrupt({"questions": questions})
    while (
        not isinstance(answers, list)
        or len(answers) != len(questions)
        or not all(isinstance(answer, str) and answer.strip() for answer in answers)
    ):
        answers = interrupt({"questions": questions, "error": "Answer each question."})
    pairs = [
        {"question": question, "answer": answer.strip()}
        for question, answer in zip(questions, answers, strict=True)
    ]
    return {"clarifications": state["clarifications"] + pairs, "questions": []}


def check_volume(state: ScoutState) -> dict:
    target = state["plan"]["target_count"]
    count = len(state["postings"])
    insufficient = count < target
    updates: dict[str, object] = {"insufficient_data": insufficient}
    if insufficient and state.get("collection_interrupted"):
        note = f"Collection stopped early with {count} eligible postings against a target of {target}."
        updates["assumptions"] = [*state["assumptions"], note]
    elif insufficient and state["retry_count"] >= MAX_RETRIES:
        note = f"Found {count} eligible postings against a target of {target} after {MAX_RETRIES} retries."
        updates["assumptions"] = [*state["assumptions"], note]
    return updates


def review_search_plan(state: ScoutState) -> dict[str, object]:
    original = state["plan"]
    answer = interrupt({"kind": "search_plan", "plan": original})
    approved = ApprovedSearch.model_validate(answer).model_dump()
    for field, fixed in (("days_back", "fixed_days_back"), ("radius_km", "fixed_radius")):
        approved[fixed] = approved[fixed] or original.get(fixed, False) or approved[field] != original.get(field)
    notes = [*state["assumptions"], "The user approved the search plan before collection."]
    updates = {"plan": approved, "assumptions": notes}
    if any(approved[field] != original[field] for field in ("country", "location")):
        market = approved["country"].upper()
        scope = f"{approved['location']} ({market})" if approved["location"] else market
        updates["details"] = {**state.get("details", {}), "location": scope}
        notes.append(f"The approved search location was {scope}.")
    return updates


def add_search(
    graph: StateGraph,
    planner: Callable[[ScoutState], SearchPlan],
    collector: Callable[[ScoutState], list[dict[str, object]]],
) -> None:
    def plan_node(state: ScoutState) -> dict:
        plan = planner(state)
        if plan["target_count"] < 1:
            raise ValueError("Search target must be positive")
        return {"plan": plan}

    def fetch(state: ScoutState) -> dict:
        try:
            return {"raw_postings": state["raw_postings"] + collector(state)}
        except CollectionError as error:
            collected = state["raw_postings"] + error.postings
            if not collected:
                raise
            return {
                "raw_postings": collected,
                "collection_interrupted": True,
                "errors": [*state["errors"], str(error)],
            }

    graph.add_node("plan_search", plan_node)
    graph.add_node("fetch", fetch)
    graph.add_node("review_search_plan", review_search_plan)
    graph.add_conditional_edges(
        "plan_search",
        lambda state: "review_search_plan" if state.get("review_plan") else "fetch",
        ["review_search_plan", "fetch"],
    )
    graph.add_edge("review_search_plan", "fetch")


def add_filtering(
    graph: StateGraph,
    filter_node: Node,
    expand: Callable[[ScoutState], SearchPlan],
    next_node: str,
) -> None:
    def broaden(state: ScoutState) -> dict:
        plan = expand(state)
        retry_count = state["retry_count"] + 1
        note = f"Search retry {retry_count} used a {plan['days_back']}-day window"
        if plan.get("radius_km") is not None:
            note += f" and a {plan['radius_km']} km radius"
        # Keep the original evidence target across all search attempts.
        return {
            "plan": {**plan, "target_count": state["plan"]["target_count"]},
            "retry_count": retry_count,
            "assumptions": [*state["assumptions"], note + "."],
        }

    graph.add_node("filter_postings", filter_node)
    graph.add_node("check_volume", check_volume)
    graph.add_node("broaden", broaden)
    graph.add_edge("fetch", "filter_postings")
    graph.add_edge("filter_postings", "check_volume")
    graph.add_conditional_edges(
        "check_volume", route_results, {"broaden": "broaden", "analyse": next_node}
    )
    graph.add_edge("broaden", "fetch")


@contextmanager
def open_graph(
    nodes: ScoutNodes | None = None,
    database: str | Path = "scout.sqlite",
    *,
    search: bool = False,
    analyse: bool = False,
    brief: bool = False,
) -> Iterator[CompiledStateGraph]:
    """Run intake, live collection and analysis, or a workflow with supplied nodes."""
    graph = StateGraph(ScoutState, input_schema=ScoutInput)
    graph.add_node("intake", intake)
    graph.add_node("assess", nodes.assess if nodes else assess_request)
    graph.add_node("clarify", clarify)
    graph.add_edge(START, "intake")
    graph.add_edge("intake", "assess")
    graph.add_edge("clarify", "assess")

    include_analysis = analyse or brief
    ready = END
    if nodes is not None:
        add_search(graph, nodes.plan_search, nodes.fetch)
        graph.add_node("analyse", nodes.analyse)
        graph.add_node("write_brief", nodes.write_brief)
        add_filtering(graph, nodes.filter_postings, nodes.broaden, "analyse")
        graph.add_edge("analyse", "write_brief")
        graph.add_edge("write_brief", END)
        ready = "plan_search"
    elif search or include_analysis:
        add_search(graph, plan_search, fetch_postings)
        if include_analysis:
            graph.add_node("start_analysis", start_analysis)
            graph.add_node("extract_skills", extract_skills)
            graph.add_node("merge_analysis", merge_analysis)
            graph.add_node("rate_market", rate_market)
            graph.add_conditional_edges(
                "start_analysis", dispatch_batches, ["extract_skills", "merge_analysis"]
            )
            graph.add_edge("extract_skills", "merge_analysis")
            graph.add_edge("merge_analysis", "rate_market")
            if brief:
                graph.add_node("write_brief", write_brief)
                graph.add_edge("rate_market", "write_brief")
                graph.add_edge("write_brief", END)
            else:
                graph.add_edge("rate_market", END)
        add_filtering(graph, filter_postings, broaden_search, "start_analysis" if include_analysis else END)
        ready = "plan_search"
    graph.add_conditional_edges(
        "assess", route_request, {"clarify": "clarify", "plan_search": ready}
    )

    with SqliteSaver.from_conn_string(str(database)) as saver:
        compiled = graph.compile(checkpointer=saver)
        yield compiled.with_config({"max_concurrency": 3}) if include_analysis else compiled
