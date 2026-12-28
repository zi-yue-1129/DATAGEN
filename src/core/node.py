from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from ..config import WORKING_DIRECTORY
from .state import State

if TYPE_CHECKING:
    from ..agents.base import BaseAgent
    from .state import State

# Set up logger
logger = logging.getLogger(__name__)


def get_state_attr(state: State | dict[str, Any], key: str, default: Any = None) -> Any:
    """Helper to safely get attributes from State whether it's Pydantic or dict."""
    if isinstance(state, dict):
        return state.get(key, default)
    return getattr(state, key, default)


def update_artifact_dict(
    current_artifacts: dict[str, str], new_output: dict[str, str] | str | Any
) -> dict[str, str]:
    """
    Update an artifact dictionary with new output.
    If output is a string (legacy), wrap it.
    A parsed report wraps the file map in "artifacts" alongside its summary.
    """
    updated = current_artifacts.copy() if current_artifacts else {}

    if isinstance(new_output, dict):
        files = new_output.get("artifacts")
        updated.update(files if isinstance(files, dict) else new_output)
    elif isinstance(new_output, str) and new_output:
        # Legacy/Fallback: Generate a timestamped key for raw string output
        # This ensures we don't lose data even if agents aren't fully migrated
        timestamp = int(time.time())
        key = f"output_{timestamp}.txt"
        summary = new_output[:100] + "..." if len(new_output) > 100 else new_output
        updated[key] = summary

    return updated


def safe_get_content(output: Any, keys: list[str], default: str = "") -> str:
    """Safely extract content from output (Pydantic, dict, or str)."""
    if isinstance(output, str):
        return output
    if isinstance(output, dict):
        for key in keys:
            if key in output:
                return str(output[key])
        return str(output)

    for key in keys:
        if hasattr(output, key):
            val = getattr(output, key, None)
            if val is not None:
                return str(val)
    return str(output) if output else default


def extract_json_from_text(text: str) -> dict[str, Any] | None:
    """Extract and parse JSON from text, handling markdown blocks."""
    if not text:
        return None

    # Try markdown block first
    json_match = re.search(r"```json\s*(.*?)\s*```", text, re.DOTALL)
    if json_match:
        try:
            return json.loads(json_match.group(1))
        except json.JSONDecodeError:
            pass

    # Try finding the first '{' and last '}'
    start_idx = text.find("{")
    end_idx = text.rfind("}")
    if start_idx != -1 and end_idx != -1:
        try:
            return json.loads(text[start_idx : end_idx + 1])
        except json.JSONDecodeError:
            pass

    return None


def get_structured_output(result: Any, agent: BaseAgent) -> Any:
    """Extract structured output from agent result, with fallback parsing."""
    # 1. Direct structured response in result dict
    if isinstance(result, dict) and "structured_response" in result:
        return result["structured_response"]

    # 2. Result itself might be the structured object (Pydantic)
    if hasattr(result, "dict") or hasattr(result, "model_dump"):
        return result

    # LangChain messages can contain text blocks alongside reasoning and tools.
    content = ""
    if isinstance(result, dict) and "messages" in result and result["messages"]:
        content = result["messages"][-1].text
    elif hasattr(result, "content"):
        content = result.content
    elif isinstance(result, str):
        content = result

    if content:
        parsed = extract_json_from_text(content)
        if parsed:
            return parsed

    return None


def agent_node(state: State, agent: BaseAgent, name: str) -> dict[str, Any]:
    """Process an agent's action and update the state accordingly."""
    logger.info(f"Processing agent: {name}")
    try:
        result = agent.invoke(state)

        # Robust structured output extraction
        output = get_structured_output(result, agent)

        # Extract content for AI message
        if output:
            content = safe_get_content(
                output, ["task", "feedback", "summary", "current_instruction"]
            )
            ai_message = AIMessage(content=content, name=name)
        else:
            # Fallback to last message or raw result
            if isinstance(result, dict) and "messages" in result:
                ai_message = result["messages"][-1]
                output = ai_message.text
            else:
                output = str(result)
                ai_message = AIMessage(content=output, name=name)

        # Base Updates
        current_messages = list(get_state_attr(state, "messages", []))
        updates = {
            "messages": current_messages + [ai_message],
            "last_active_agent": name,
        }

        # StateUpdater Protocol
        if hasattr(agent, "get_state_updates"):
            agent_updates = agent.get_state_updates(state, output)
            if agent_updates:
                updates.update(agent_updates)

        # Increment workflow step counter
        current_step = get_state_attr(state, "step_count", 0)
        updates["step_count"] = current_step + 1

        # Track completed tasks for workflow progress monitoring
        current_instruction = get_state_attr(state, "current_instruction", None)
        if current_instruction:
            completed = list(get_state_attr(state, "completed_tasks", []))
            if current_instruction not in completed:
                completed.append(current_instruction)
                updates["completed_tasks"] = completed

        return updates

    except Exception as e:
        logger.error(f"Error in {name}: {str(e)}", exc_info=True)
        current_messages = list(get_state_attr(state, "messages", []))
        return {
            "messages": current_messages
            + [AIMessage(content=f"Error: {str(e)}", name=name)],
            "last_active_agent": name,
            # A failed run is still a step, so the step limit also ends a loop
            # whose agent keeps failing.
            "step_count": get_state_attr(state, "step_count", 0) + 1,
        }


def human_choice_node(state: State) -> dict[str, Any]:
    """Handle human input to choose the next step."""
    print("Please choose the next step:")
    print("1. Regenerate hypothesis")
    print("2. Continue the research process")

    while True:
        choice = input("Please enter your choice (1 or 2): ")
        if choice in ["1", "2"]:
            break
        print("Invalid input, please try again.")

    current_messages = list(get_state_attr(state, "messages", []))
    updates: dict[str, Any] = {
        "messages": current_messages,
        "last_active_agent": "human",
    }

    if choice == "1":
        modification_areas = input("Specify areas to modify: ")
        updates["messages"] = current_messages + [
            HumanMessage(content=f"Regenerate hypothesis. Areas: {modification_areas}")
        ]
        updates["hypothesis"] = None  # Clear hypothesis
    else:
        updates["messages"] = current_messages + [
            HumanMessage(content="Continue the research process")
        ]
        updates["current_instruction"] = "Continue the research process"

    return updates


def create_message(message: Any, name: str) -> BaseMessage:
    """Create a BaseMessage object based on the message type."""
    if isinstance(message, dict):
        content = message.get("content", "")
        message_type = str(message.get("type", "ai")).lower()
    else:
        content = getattr(message, "content", str(message))
        message_type = str(getattr(message, "type", "ai")).lower()

    return (
        HumanMessage(content=content)
        if message_type == "human"
        else AIMessage(content=content, name=name)
    )


def note_agent_node(state: State, agent: BaseAgent, name: str) -> dict[str, Any]:
    """Process the note agent's action and update the entire state."""
    logger.info(f"Processing note agent: {name}")
    try:
        current_messages = list(get_state_attr(state, "messages", []))

        # Context window management
        head_messages: list[BaseMessage] = []
        tail_messages: list[BaseMessage] = []
        processing_messages = current_messages

        if len(current_messages) > 6:
            head_messages = list(current_messages[:2])
            tail_messages = list(current_messages[-2:])
            # Create a localized state for the agent with trimmed messages
            # Note: We need to pass a dict-like object if agent expects it
            processing_messages = list(current_messages[2:-2])
            logger.debug("Trimmed messages for processing")

        # Prepare state for invocation (cast to dict if needed for compatibility)
        invoke_state = state.dict() if hasattr(state, "dict") else dict(state)
        invoke_state["messages"] = processing_messages

        result = agent.invoke(invoke_state)
        output = get_structured_output(result, agent)

        if not output:
            logger.error(
                f"Note agent {name} failed to return structured response. Result: {str(result)[:500]}"
            )
            # Try to use raw message if available
            raw_content = ""
            if isinstance(result, dict) and "messages" in result and result["messages"]:
                raw_content = result["messages"][-1].content
            elif hasattr(result, "content"):
                raw_content = result.content

            return _create_error_state(
                state,
                AIMessage(
                    content=f"Error: Agent {name} failed to return structured response. Raw: {raw_content[:200]}",
                    name=name,
                ),
                name,
                "Missing structured response",
            )

        # Map NoteState output fields to New State Schema
        # Use helper for safe attribute access
        def safe_get(obj, key, default=""):
            if isinstance(obj, dict):
                return obj.get(key, default)
            return getattr(obj, key, default)

        new_messages_data = safe_get(output, "messages", [])
        new_messages = (
            [create_message(msg, name) for msg in new_messages_data]
            if isinstance(new_messages_data, list)
            else []
        )
        messages: list[BaseMessage] = (
            list(new_messages) if new_messages else list(processing_messages)
        )
        combined_messages = head_messages + messages + tail_messages

        updated_state = {
            "messages": combined_messages,
            "hypothesis": str(safe_get(output, "hypothesis", "")),
            # Semantic Mapping
            "current_instruction": str(
                safe_get(output, "current_instruction", safe_get(output, "process", ""))
            ),
            "next_workflow_step": str(
                safe_get(
                    output,
                    "next_workflow_step",
                    safe_get(output, "process_decision", ""),
                )
            ),
            # Artifact Mapping
            "search_artifacts": update_artifact_dict(
                {},
                str(
                    safe_get(
                        output,
                        "search_artifacts",
                        safe_get(output, "searcher_state", ""),
                    )
                ),
            ),
            "data_viz_artifacts": update_artifact_dict(
                {},
                str(
                    safe_get(
                        output,
                        "data_viz_artifacts",
                        safe_get(output, "visualization_state", ""),
                    )
                ),
            ),
            "code_artifacts": update_artifact_dict(
                {},
                str(
                    safe_get(
                        output, "code_artifacts", safe_get(output, "code_state", "")
                    )
                ),
            ),
            "report_artifacts": update_artifact_dict(
                {},
                str(
                    safe_get(
                        output,
                        "report_artifacts",
                        safe_get(output, "report_section", ""),
                    )
                ),
            ),
            "quality_feedback": str(
                safe_get(
                    output, "quality_feedback", safe_get(output, "quality_review", "")
                )
            ),
            "needs_revision": bool(safe_get(output, "needs_revision", False)),
            "last_active_agent": "note_agent",
        }

        return updated_state

    except Exception as e:
        logger.error(f"Unexpected error in note_agent_node: {e}", exc_info=True)
        return _create_error_state(
            state,
            AIMessage(content=f"Unexpected error: {str(e)}", name=name),
            name,
            "Unexpected error",
        )


def _create_error_state(
    state: State, error_message: AIMessage, name: str, error_type: str
) -> dict[str, Any]:
    """Create an error state when an exception occurs."""
    logger.info(f"Creating error state for {name}: {error_type}")

    # Base on current state
    current_dict = state.dict() if hasattr(state, "dict") else dict(state)

    current_dict["messages"] = list(get_state_attr(state, "messages", [])) + [
        error_message
    ]
    current_dict["last_active_agent"] = name

    return current_dict


def human_review_node(state: State) -> dict[str, Any]:
    """Display current state and handle user interaction."""
    try:
        print("Current research progress:")
        print(state)
        print("\nDo you need additional analysis or modifications?")

        while True:
            user_input = input(
                "Enter 'yes' to continue analysis, or 'no' to end the research: "
            ).lower()
            if user_input in ["yes", "no"]:
                break

        updates: dict[str, Any] = {"last_active_agent": "human"}

        if user_input == "yes":
            while True:
                req = input("Please enter your request: ").strip()
                if req:
                    updates["messages"] = [HumanMessage(content=req)]
                    updates["needs_revision"] = True
                    break
        else:
            updates["needs_revision"] = False
            updates["revision_count"] = 0

        return updates

    except Exception as e:
        logger.error(f"Error in human_review: {str(e)}", exc_info=True)
        current_messages = list(get_state_attr(state, "messages", []))
        return {
            "messages": current_messages
            + [AIMessage(content=f"Error: {str(e)}", name="human_review")]
        }


def refiner_node(state: State, agent: BaseAgent, name: str) -> dict[str, Any]:
    """Process report materials with refiner agent."""
    try:
        storage_path = Path(WORKING_DIRECTORY)
        materials = []

        # Gather materials (simplified)
        for fpath in storage_path.glob("*.md"):
            with open(fpath, encoding="utf-8") as f:
                materials.append(f"MD file '{fpath.name}':\n{f.read()}")

        combined_materials = "\n\n".join(materials)
        report_content = f"Report materials:\n{combined_materials}"

        # Create refiner state wrapper
        # We might need to construct a proper input if refiner expects specific keys
        refiner_input = state.dict() if hasattr(state, "dict") else dict(state)
        refiner_input["messages"] = [HumanMessage(content=report_content)]

        result = agent.invoke(refiner_input)
        output = result.get("messages")[-1].content

        current_messages = list(get_state_attr(state, "messages", []))
        return {
            "messages": current_messages + [AIMessage(content=output, name=name)],
            "last_active_agent": name,
        }

    except Exception as e:
        logger.error(f"Error in {name}: {str(e)}", exc_info=True)
        current_messages = list(get_state_attr(state, "messages", []))
        return {
            "messages": current_messages
            + [AIMessage(content=f"Error: {str(e)}", name=name)]
        }


logger.info("Agent processing module initialized")
