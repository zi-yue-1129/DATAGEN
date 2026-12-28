"""Workflow state updates from LangChain text and content blocks."""

from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.base import BaseAgent
from src.core.node import agent_node, update_artifact_dict
from src.core.state import State


@pytest.mark.parametrize(
    ("text", "output"),
    [
        ('{"summary":"Finished"}', {"summary": "Finished"}),
        ("A plain report", "A plain report"),
    ],
)
def test_agent_node_reads_text_blocks(text: str, output: object) -> None:
    """Read all text parts and exclude reasoning from the report."""
    message = AIMessage(
        content=[
            {"type": "reasoning", "reasoning": "working"},
            {"type": "text", "text": text[:6]},
            {"type": "text", "text": text[6:]},
        ]
    )
    agent = Mock(spec=BaseAgent)
    agent.invoke.return_value = {"messages": [message]}
    agent.get_state_updates.return_value = {}
    state = State()

    updates = agent_node(state, agent, "report_agent")

    agent.get_state_updates.assert_called_once_with(state, output)
    assert updates["messages"][-1].text == (
        "Finished" if isinstance(output, dict) else text
    )


def test_report_from_json_keeps_the_artifact_map_flat() -> None:
    """Fallback JSON includes a summary alongside the file descriptions."""
    existing = {"table.csv": "Prior results"}
    files = {"report.md": "New report"}
    output = {"summary": "Finished", "artifacts": files}
    assert update_artifact_dict(existing, output) == {**existing, **files}
    assert update_artifact_dict(existing, files) == {**existing, **files}
