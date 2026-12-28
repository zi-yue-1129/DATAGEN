"""Shared ChatOpenAI settings for the named gateways."""

import os
from typing import Any
from urllib.parse import urlsplit

from pydantic import SecretStr


def gateway_options(
    options: dict[str, Any], *, key_env: str, default_url: str
) -> dict[str, Any]:
    """Resolve a gateway's dedicated credential and the SDK's base URL."""
    key = options.get("api_key") or os.getenv(key_env)
    if isinstance(key, SecretStr):
        key = key.get_secret_value()
    if isinstance(key, str):
        key = SecretStr(key.strip())
    if not key:
        raise ValueError(f"{key_env} is required")

    # An empty YAML base_url would otherwise select the global OpenAI endpoint.
    base = (options.get("base_url") or "").strip() or default_url
    url = urlsplit(base)
    path = url.path.rstrip("/")
    for route in ("/chat/completions", "/responses"):
        if path.endswith(route):
            path = path.removesuffix(route).rstrip("/")
            break
    return {**options, "api_key": key, "base_url": url._replace(path=path).geturl()}
