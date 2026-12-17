"""Retained relational reads must not be reused as current report authority."""

from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from app.services.chat_providers.pydantic_ai_provider import _refresh_relational_history


def test_prior_direct_and_context_reads_are_not_retained_as_current_evidence():
    """Retain pairing, user input and unrelated effects; never modify checkpoints."""
    old_direct = ToolReturnPart(
        tool_name="integral_recall_relationships",
        tool_call_id="direct",
        content={"relational_report_ready": True},
    )
    old_context = ToolReturnPart(
        tool_name="integral_recall_relationships",
        tool_call_id="context",
        content={
            "coverage": "bounded_lexical_history_and_current_graph",
            "tasks": [{"due_date": "2026-12-12"}],
        },
    )
    other = ToolReturnPart(
        tool_name="unrelated_read", tool_call_id="other", content={"state": "settled"}
    )
    history = [
        ModelRequest(parts=[UserPromptPart("Earlier question")]),
        ModelResponse(
            parts=[
                ToolCallPart(
                    "integral_recall_relationships",
                    {"subjects": ["venue brief"]},
                    "direct",
                )
            ]
        ),
        ModelRequest(parts=[old_direct]),
        ModelResponse(parts=[TextPart("Old direct answer and deadline 2026-12-12")]),
        ModelRequest(parts=[UserPromptPart("Mixed follow-up")]),
        ModelResponse(
            parts=[
                ToolCallPart(
                    "integral_recall_relationships",
                    {"subjects": ["venue brief"], "presentation": "context"},
                    "context",
                )
            ]
        ),
        ModelRequest(parts=[old_context, other]),
        ModelResponse(parts=[TextPart("Other workflow settled.")]),
    ]
    result = _refresh_relational_history(history)
    assert result[2].parts[0].tool_call_id == "direct"
    assert result[2].parts[0].content["prior_relational_read"]
    assert "2026-12-12" not in result[3].parts[0].content
    assert result[6].parts[0].tool_call_id == "context"
    assert result[6].parts[0].content["prior_relational_read"]
    assert result[6].parts[1] == other
    assert result[7] == history[7]
    assert old_direct.content["relational_report_ready"]
    assert "tasks" in old_context.content
