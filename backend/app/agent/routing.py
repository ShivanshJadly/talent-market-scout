from typing import Literal

from .state import ScoutState

MAX_RETRIES = 2


def route_request(state: ScoutState) -> Literal["clarify", "plan_search"]:
    return "clarify" if state["questions"] else "plan_search"


def route_results(state: ScoutState) -> Literal["broaden", "analyse"]:
    if (
        state["insufficient_data"] and state["retry_count"] < MAX_RETRIES
        and not state.get("collection_interrupted")
    ):
        return "broaden"
    return "analyse"
