from __future__ import annotations

from typing import Any

from langchain_openai import ChatOpenAI

from .base import BaseProvider
from .gateway import gateway_options


class AtlasCloudChatOpenAI(ChatOpenAI):
    """ChatOpenAI client configured for Atlas Cloud's compatible API."""

    def __init__(self, **kwargs: Any) -> None:
        """Initializes the client with Atlas Cloud credentials and endpoint.

        Args:
            **kwargs: ChatOpenAI keyword arguments from the agent model config.
                An explicit ``api_key`` or ``base_url`` overrides the defaults.

        Raises:
            ValueError: If no API key is passed and ``ATLASCLOUD_API_KEY`` is
                unset.
        """
        super().__init__(
            **gateway_options(
                kwargs,
                key_env="ATLASCLOUD_API_KEY",
                default_url="https://api.atlascloud.ai/v1",
            )
        )


class AtlasCloudProvider(BaseProvider):
    """Provider for models exposed by Atlas Cloud."""

    def get_model_class(self) -> type[Any]:
        """Returns the Atlas Cloud ChatOpenAI class."""
        return AtlasCloudChatOpenAI
