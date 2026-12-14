"""Tests for optional WebRouter search and extraction, isolated from application startup."""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

TOOLS = Path(__file__).resolve().parents[1] / "src" / "tools"
URL = "https://example.com"


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def router(monkeypatch):
    instance = Mock()
    router_class = Mock(return_value=instance)
    monkeypatch.setitem(sys.modules, "web_router", Mock(WebRouter=router_class))
    module = load_module("_webrouter_under_test", TOOLS / "webrouter.py")
    return SimpleNamespace(module=module, cls=router_class, instance=instance)


def result(title, description, url, content=None):
    return SimpleNamespace(
        title=title, description=description, url=url, content=content
    )


def extracted(content=None, error=None):
    documents = [SimpleNamespace(content=content)] if content is not None else []
    failures = [SimpleNamespace(error=error)] if error else []
    return SimpleNamespace(documents=documents, failures=failures)


def test_router_ignores_environment_keys_and_is_reused(router):
    router.instance.search.return_value = SimpleNamespace(results=[])
    router.module.webrouter_search("first")
    router.module.webrouter_search("second")
    router.cls.assert_called_once_with(use_environment=False)


def test_search_formats_results_like_google_search(router):
    router.instance.search.return_value = SimpleNamespace(
        results=[
            result("数据分析", "中文摘要", f"{URL}/1"),
            result(None, None, f"{URL}/2", content="page text"),
        ]
    )
    assert router.module.webrouter_search("数据分析", max_results=2) == (
        f"数据分析\n中文摘要\n{URL}/1\n\nNo Title\npage text\n{URL}/2"
    )
    router.instance.search.assert_called_once_with("数据分析", max_results=2)


def test_search_caps_results(router):
    router.instance.search.return_value = SimpleNamespace(
        results=[result(str(i), "s", f"{URL}/{i}") for i in range(4)]
    )
    assert router.module.webrouter_search("q", max_results=2).count(URL) == 2


def test_search_without_results(router):
    router.instance.search.return_value = SimpleNamespace(results=[])
    assert router.module.webrouter_search("q") == "No results found"


def test_search_error_uses_tool_error_result(router):
    router.instance.search.side_effect = RuntimeError("all backends failed")
    assert router.module.webrouter_search("q") == "Error: all backends failed"


def test_extract_mixed_batch_keeps_order_and_names_failed_urls(router):
    router.instance.extract.side_effect = [
        extracted("first"),
        extracted(error="HTTP 404"),
        RuntimeError("timeout"),
        extracted(),
        extracted("fifth"),
    ]
    urls = [f"{URL}/{i}" for i in range(1, 6)]
    assert router.module.webrouter_extract(urls) == (
        f"first\n\nError: {URL}/2: HTTP 404\n\nError: {URL}/3: timeout\n\n"
        f"Error: {URL}/4: WebRouter did not return webpage content\n\nfifth"
    )
    assert [c.args for c in router.instance.extract.call_args_list] == [
        (url,) for url in urls
    ]


@pytest.mark.parametrize("installed", [False, True])
def test_factory_registration_preserves_existing_tools(monkeypatch, installed):
    # Stub unrelated integrations, as in the isolated core-module tests.
    monkeypatch.delenv("MONID_API_KEY", raising=False)
    find_spec = importlib.util.find_spec
    monkeypatch.setattr(
        importlib.util,
        "find_spec",
        lambda name, *a: (
            (object() if installed else None)
            if name == "web_router"
            else find_spec(name, *a)
        ),
    )
    dependencies = {
        "langchain.tools": "BaseTool",
        "langchain_community.agent_toolkits.load_tools": "load_tools",
        "langchain_community.tools": "WikipediaQueryRun",
        "langchain_community.utilities": "WikipediaAPIWrapper",
        "langchain_core.tools": "tool",
        "_wr_test.logger": "setup_logger",
        "_wr_test.tools.basetool": "execute_code execute_command list_directory",
        "_wr_test.tools.FileEdit": "collect_data create_document edit_document read_document",
        "_wr_test.tools.internet": "google_search scrape_webpages",
    }
    for name, attributes in dependencies.items():
        module = ModuleType(name)
        for attribute in attributes.split():
            stub = type("BaseTool", (), {}) if attribute == "BaseTool" else Mock()
            setattr(module, attribute, stub)
        monkeypatch.setitem(sys.modules, name, module)
    real = load_module("_wr_test.tools.webrouter", TOOLS / "webrouter.py")
    monkeypatch.setitem(sys.modules, "_wr_test.tools.webrouter", real)
    factory = load_module("_wr_test.tools.factory", TOOLS / "factory.py").ToolFactory
    names = factory.list_available_tools()
    assert ("webrouter_search" in names) == installed
    assert ("webrouter_extract" in names) == installed
    existing = (
        "execute_code execute_command list_directory create_document read_document "
        "edit_document collect_data google_search scrape_webpages wikipedia arxiv"
    )
    assert names[:11] == existing.split()
