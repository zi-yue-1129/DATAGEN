"""Tests for how MCP tool adapters forward optional arguments."""

import asyncio
from typing import Any
from unittest.mock import Mock

import pytest

SCHEMA = {
    "type": "object",
    "properties": {
        "query": {"type": "string"},
        "count": {"type": "integer"},
        "freshness": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        "region": {"type": "string", "nullable": True},
    },
    "required": ["query"],
}


@pytest.fixture
def adapter_and_calls(monkeypatch):
    mcp_tools = pytest.importorskip("src.tools.mcp_tools")
    import src.core.mcp_manager as mcp_manager

    calls: list[dict[str, Any]] = []

    async def call_tool(server, name, arguments):
        calls.append(arguments)
        return "ok"

    manager = Mock()
    manager.call_tool = call_tool
    manager._main_loop = None
    monkeypatch.setattr(mcp_manager, "get_mcp_manager", lambda: manager)
    tool = mcp_tools.create_mcp_tool_adapter("you-search", "Search", SCHEMA, "web")
    return tool, calls


def invoke(tool, args, sync):
    if sync:
        tool.invoke(args)
    else:
        asyncio.run(tool.ainvoke(args))


@pytest.mark.parametrize("sync", [False, True])
def test_omitted_optional_arguments_are_not_sent(adapter_and_calls, sync):
    tool, calls = adapter_and_calls
    invoke(tool, {"query": "q", "count": 2}, sync)
    assert calls == [{"query": "q", "count": 2}]


@pytest.mark.parametrize("sync", [False, True])
@pytest.mark.parametrize("name", ["freshness", "region"])
def test_explicit_null_is_kept_when_schema_allows_it(adapter_and_calls, sync, name):
    tool, calls = adapter_and_calls
    invoke(tool, {"query": "q", name: None}, sync)
    assert calls == [{"query": "q", name: None}]


@pytest.mark.parametrize("sync", [False, True])
def test_explicit_null_is_dropped_when_schema_does_not_allow_it(
    adapter_and_calls, sync
):
    tool, calls = adapter_and_calls
    invoke(tool, {"query": "q", "count": None}, sync)
    assert calls == [{"query": "q"}]


def test_tool_call_input_keeps_explicit_null(adapter_and_calls):
    tool, calls = adapter_and_calls
    tool.invoke(
        {
            "name": tool.name,
            "args": {"query": "q", "freshness": None},
            "id": "1",
            "type": "tool_call",
        }
    )
    assert calls == [{"query": "q", "freshness": None}]


def test_concurrent_calls_keep_their_own_arguments(adapter_and_calls):
    tool, calls = adapter_and_calls

    async def run():
        await asyncio.gather(
            tool.ainvoke({"query": "a", "freshness": None}),
            tool.ainvoke({"query": "b"}),
        )

    asyncio.run(run())
    assert sorted(calls, key=lambda c: c["query"]) == [
        {"query": "a", "freshness": None},
        {"query": "b"},
    ]
