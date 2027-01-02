"""Tests for the optional AI API (aiapi.network) LLM provider."""

from unittest.mock import patch

import pytest
from pydantic import SecretStr

from src.llm.aiapi_network import AIAPINetworkChatOpenAI, AIAPINetworkProvider
from src.llm.factory import ProviderFactory


def test_factory_creates_aiapi_network_provider() -> None:
    """The factory maps "aiapi-network" to the provider and its model class."""
    provider = ProviderFactory().create_provider("aiapi-network")

    assert isinstance(provider, AIAPINetworkProvider)
    assert provider.get_model_class() is AIAPINetworkChatOpenAI


@pytest.mark.parametrize("config", [{}, {"base_url": None}, {"base_url": ""}])
def test_aiapi_network_model_uses_its_own_endpoint(
    monkeypatch: pytest.MonkeyPatch, config: dict[str, str | None]
) -> None:
    """A missing or blank base_url gives the AI API endpoint."""
    monkeypatch.setenv("AIAPI_NETWORK_API_KEY", "test-key")

    with patch("src.llm.aiapi_network.ChatOpenAI.__init__", return_value=None) as init:
        AIAPINetworkChatOpenAI(model="glm-5.3-flash", temperature=1.0, **config)

    init.assert_called_once_with(
        api_key=SecretStr("test-key"),
        base_url="https://api.aiapi.network/v1",
        model="glm-5.3-flash",
        temperature=1.0,
    )


def test_aiapi_network_model_keeps_explicit_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An explicit api_key and base_url win, and a SecretStr is not wrapped twice."""
    monkeypatch.delenv("AIAPI_NETWORK_API_KEY", raising=False)

    with patch("src.llm.aiapi_network.ChatOpenAI.__init__", return_value=None) as init:
        AIAPINetworkChatOpenAI(
            model="glm-5.3-flash",
            api_key=SecretStr("test-key"),
            base_url="http://localhost:8080/v1",
        )

    assert init.call_args.kwargs["api_key"].get_secret_value() == "test-key"
    assert init.call_args.kwargs["base_url"] == "http://localhost:8080/v1"


def test_aiapi_network_model_requires_its_own_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A missing key raises instead of sending OPENAI_API_KEY to AI API."""
    monkeypatch.delenv("AIAPI_NETWORK_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key-must-not-leak")

    with pytest.raises(ValueError, match="AIAPI_NETWORK_API_KEY"):
        AIAPINetworkChatOpenAI(model="glm-5.3-flash")
