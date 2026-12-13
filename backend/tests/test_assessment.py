import json
from unittest.mock import Mock

import pytest
from langgraph.types import Command
from pydantic import ValidationError

from backend.app.agent.assessment import RequestAssessment
from backend.app.agent.graph import open_graph


def test_gemini_assessment_reassesses_answers_after_restart(monkeypatch, tmp_path):
    client = Mock()
    monkeypatch.setattr("backend.app.agent.assessment.gemini", lambda: client)
    model = client.with_structured_output.return_value
    model.invoke.side_effect = [
        RequestAssessment(questions=["Which engineering discipline?"]),
        RequestAssessment(questions=["Civil, mechanical, or software engineering?"]),
        RequestAssessment(role="Civil Engineer", location="Texas", questions=[]),
        RequestAssessment(role="Data Analyst", location="Bangalore", questions=[]),
    ]
    database = tmp_path / "intake.sqlite"
    config = {"configurable": {"thread_id": "ambiguous"}}

    with open_graph(database=database) as graph:
        paused = graph.invoke({"request": "Engineer, Texas"}, config)
    assert paused["__interrupt__"][0].value == {
        "questions": ["Which engineering discipline?"]
    }

    with open_graph(database=database) as graph:
        follow_up = graph.invoke(Command(resume=["Any engineer"]), config)
        assert follow_up["__interrupt__"][0].value["questions"] == [
            "Civil, mechanical, or software engineering?"
        ]
        ready = graph.invoke(Command(resume=["Civil"]), config)
        assert "__interrupt__" not in ready
        assert graph.get_state(config).next == ()
        clear = graph.invoke(
            {"request": "Data Analyst, Bangalore"},
            {"configurable": {"thread_id": "clear"}},
        )
    assert ready["details"] == {"role": "Civil Engineer", "location": "Texas"}
    assert "__interrupt__" not in clear
    assert clear["details"] == {"role": "Data Analyst", "location": "Bangalore"}
    client.with_structured_output.assert_called_with(RequestAssessment, method="json_schema")
    reassessment_messages = model.invoke.call_args_list[2].args[0]
    assert json.loads(reassessment_messages[1].content) == {
        "request": "Engineer, Texas",
        "clarifications": [
            {"question": "Which engineering discipline?", "answer": "Any engineer"},
            {"question": "Civil, mechanical, or software engineering?", "answer": "Civil"},
        ],
    }


@pytest.mark.parametrize("questions", [[], [" "], ["One", "Two", "Three", "Four"]])
def test_assessment_rejects_missing_details_or_invalid_questions(questions):
    with pytest.raises(ValidationError):
        RequestAssessment(location="Texas", questions=questions)
