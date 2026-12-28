"""Exercise the installed LangChain and OpenAI clients without a network."""

import json
from typing import Any

import httpx
import pytest
from langchain_core.tools import tool
from pydantic import BaseModel

from src.llm.factory import ProviderFactory


class Finding(BaseModel):
    """A minimal structured research result."""

    topic: str


@tool
def lookup(topic: str) -> str:
    """Look up a research topic."""
    return topic


def test_xindu_requires_its_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """An OpenAI key alone must not enable a third-party gateway."""
    monkeypatch.setenv("OPENAI_API_KEY", "other-key")
    monkeypatch.delenv("XINDU_API_KEY", raising=False)
    model_class = ProviderFactory().create_provider("xindu").get_model_class()
    with pytest.raises(ValueError, match="XINDU_API_KEY"):
        model_class(model="gpt-6.3-astra")


def test_xindu_tool_and_structured_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    """The actual Responses client can bind tools and return a typed result."""
    monkeypatch.setenv("XINDU_API_KEY", "test-xindu")
    model_name = "gpt-6.3-astra"
    bodies: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://xindu.xyz/v1/responses"
        assert request.headers["authorization"] == "Bearer test-xindu"
        body = json.loads(request.content)
        assert body["model"] == model_name
        bodies.append(body)
        item: dict[str, Any]
        if body.get("tools"):
            item = {
                "type": "function_call",
                "id": "fc_1",
                "call_id": "call_1",
                "name": "lookup",
                "arguments": '{"topic":"weather"}',
                "status": "completed",
            }
        else:
            item = {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {
                        "type": "output_text",
                        "text": '{"topic":"weather"}',
                        "annotations": [],
                    }
                ],
            }
        return httpx.Response(
            200,
            json={
                "object": "response",
                "id": "resp_1",
                "status": "completed",
                "model": model_name,
                "created_at": 1,
                "output": [item],
            },
        )

    model_class = ProviderFactory().create_provider("xindu").get_model_class()
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = model_class(model=model_name, http_client=client)
        result = model.bind_tools([lookup]).invoke("Choose a topic")
        assert result.tool_calls[0]["name"] == "lookup"
        assert result.tool_calls[0]["args"] == {"topic": "weather"}
        finding = model.with_structured_output(Finding).invoke("Return the topic")
        assert finding == Finding(topic="weather")

    assert len(bodies) == 2
    assert bodies[0]["tools"][0]["name"] == "lookup"
    assert bodies[1]["text"]["format"]["type"] == "json_schema"


@pytest.mark.parametrize("model_name", ["claude-opus-5-6", "gemini-4-argon"])
def test_xindu_chat_route_and_explicit_key(model_name: str) -> None:
    """Non-Responses models use Chat Completions with the caller's options."""
    paths: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        paths.append(str(request.url))
        assert request.headers["authorization"] == "Bearer explicit-key"
        assert json.loads(request.content)["model"] == model_name
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl_1",
                "model": model_name,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    model_class = ProviderFactory().create_provider("xindu").get_model_class()
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = model_class(
            model=model_name, api_key="explicit-key", max_retries=1, http_client=client
        )
        assert model.max_retries == 1
        assert model.invoke("test").content == "ok"
    assert paths == ["https://xindu.xyz/v1/chat/completions"]
