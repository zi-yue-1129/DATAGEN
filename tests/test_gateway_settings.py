"""Gateway configuration as seen by the installed OpenAI client."""

import httpx
import pytest
from pydantic import SecretStr

from src.llm.factory import ProviderFactory


@pytest.mark.parametrize(
    ("provider", "default_url"),
    [
        ("atlascloud", "https://api.atlascloud.ai/v1"),
        ("orcarouter", "https://api.orcarouter.ai/v1"),
    ],
)
@pytest.mark.parametrize(
    "base_url",
    [
        None,
        "",
        "  ",
        "https://proxy.example/team/v1",
        "https://proxy.example/team/v1/chat/completions/",
        "https://proxy.example/team/v1/responses",
    ],
)
def test_gateway_request_destination(
    monkeypatch: pytest.MonkeyPatch,
    provider: str,
    default_url: str,
    base_url: str | None,
) -> None:
    """An empty YAML override must behave like an omitted base URL."""
    monkeypatch.setenv("OPENAI_API_BASE", "https://unrelated.example/v1")
    monkeypatch.setenv("OPENAI_API_KEY", "other-key")
    monkeypatch.setenv(f"{provider.upper()}_API_KEY", "gateway-key")
    sent: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl_test",
                "model": "example",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }
                ],
            },
        )

    model_class = ProviderFactory().create_provider(provider).get_model_class()
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        model = model_class(model="example", base_url=base_url, http_client=client)
        assert model.invoke("test").content == "ok"
    expected = (
        "https://proxy.example/team/v1"
        if base_url and base_url.strip()
        else default_url
    )
    assert [str(req.url) for req in sent] == [f"{expected}/chat/completions"]
    assert sent[0].headers["authorization"] == "Bearer gateway-key"


@pytest.mark.parametrize("provider", ["atlascloud", "orcarouter"])
@pytest.mark.parametrize("api_key", ["  ", SecretStr("  ")])
def test_blank_gateway_key_is_missing(
    monkeypatch: pytest.MonkeyPatch, provider: str, api_key: str | SecretStr
) -> None:
    """Whitespace is not a credential, including in a secret setting."""
    variable = f"{provider.upper()}_API_KEY"
    monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "other-key")
    model_class = ProviderFactory().create_provider(provider).get_model_class()
    with pytest.raises(ValueError, match=variable):
        model_class(model="example", api_key=api_key)
