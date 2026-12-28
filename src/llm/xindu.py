"""Optional Xindu models for individual agents."""

from typing import Any

from langchain_openai import ChatOpenAI

from .base import BaseProvider
from .gateway import gateway_options


class XinduChatOpenAI(ChatOpenAI):
    """Use the selected model's API with the agent's normal retry policy."""

    def __init__(self, **kwargs: Any) -> None:
        """Use XINDU_API_KEY unless the caller supplies its own key."""
        model = kwargs.get("model", kwargs.get("model_name"))
        kwargs.setdefault("use_responses_api", model == "gpt-6.3-astra")
        super().__init__(
            **gateway_options(
                kwargs,
                key_env="XINDU_API_KEY",
                default_url="https://xindu.xyz/v1",
            )
        )


class XinduProvider(BaseProvider):
    """Provide access to Xindu via LangChain's OpenAI client."""

    def get_model_class(self) -> type[XinduChatOpenAI]:
        """Return the chat model class used by the agent factory."""
        return XinduChatOpenAI
