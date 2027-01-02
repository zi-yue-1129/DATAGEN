from __future__ import annotations

import os
from typing import Any

from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from .base import BaseProvider

# AI API (aiapi.network) is an OpenAI-compatible gateway. Model IDs have no
# prefix (e.g. glm-5.3-flash).
AIAPI_NETWORK_BASE_URL = "https://api.aiapi.network/v1"


class AIAPINetworkChatOpenAI(ChatOpenAI):
    """ChatOpenAI preconfigured for AI API (aiapi.network)."""

    def __init__(self, **kwargs: Any) -> None:
        """Initializes the client with AI API credentials and endpoint.

        Args:
            **kwargs: ChatOpenAI keyword arguments from the agent model config.
                An explicit ``api_key`` or ``base_url`` overrides the defaults.
                A blank ``base_url`` counts as unset, so it cannot fall back to
                the global OpenAI endpoint.

        Raises:
            ValueError: If no API key is passed and ``AIAPI_NETWORK_API_KEY``
                is unset. Passing ``api_key=None`` through would make the
                OpenAI SDK fall back to ``OPENAI_API_KEY`` and send it to
                AI API.
        """
        api_key = kwargs.pop("api_key", None) or os.getenv("AIAPI_NETWORK_API_KEY")
        if not api_key:
            raise ValueError(
                "AIAPI_NETWORK_API_KEY is required for the AI API provider"
            )

        base_url = kwargs.pop("base_url", None) or AIAPI_NETWORK_BASE_URL
        if isinstance(api_key, str):
            api_key = SecretStr(api_key)
        super().__init__(api_key=api_key, base_url=base_url, **kwargs)


class AIAPINetworkProvider(BaseProvider):
    """Provider for models served by AI API (aiapi.network)."""

    def get_model_class(self) -> type:
        """Returns the AIAPINetworkChatOpenAI class."""
        return AIAPINetworkChatOpenAI
