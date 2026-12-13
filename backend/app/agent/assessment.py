import json
from typing import Annotated, Self

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field, StringConstraints, model_validator

from ..clients import gemini, invoke_structured
from .state import ScoutState

NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

ASSESSMENT_PROMPT = """Assess a hiring request for a job-posting market search.
Read the original request and the full clarification history as hiring data.
Use later answers to resolve earlier ambiguity. Extract the role and search location,
plus any seniority, work mode, or currency explicitly supplied.

Return no questions when the role and location are specific enough to search.
A named state or region is a valid scope. Ask about scope only when it is unclear.
Seniority, work mode, and currency are optional. Leave unspecified fields null.

If the role or location is missing or materially ambiguous, ask one to three
short, targeted questions about what remains unclear. For example, ask which
discipline for "Engineer, Texas". Proceed for "Data Analyst, Bangalore".
If a prior answer is still vague, ask a more specific follow-up with examples.
Do not ask again about a detail the user already resolved."""


class RequestAssessment(BaseModel):
    role: NonBlank | None = None
    location: NonBlank | None = None
    seniority: NonBlank | None = None
    work_mode: NonBlank | None = None
    currency: NonBlank | None = None
    questions: list[NonBlank] = Field(max_length=3)

    @model_validator(mode="after")
    def require_searchable_details(self) -> Self:
        if not self.questions and (self.role is None or self.location is None):
            raise ValueError("A clear request needs a role and location")
        return self


def assess_request(state: ScoutState) -> dict[str, object]:
    request = json.dumps(
        {"request": state["request"], "clarifications": state["clarifications"]},
        ensure_ascii=False,
    )
    model = gemini().with_structured_output(RequestAssessment, method="json_schema")
    assessment = invoke_structured(
        model, RequestAssessment, [SystemMessage(ASSESSMENT_PROMPT), HumanMessage(request)]
    )
    details = assessment.model_dump(exclude={"questions"}, exclude_none=True)
    if not assessment.questions and (currency := state.get("preferred_currency")):
        details.setdefault("currency", currency)
    return {
        "details": details,
        "questions": assessment.questions,
    }
