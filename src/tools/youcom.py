"""Web search through You.com's keyed Search API.

Requires YDC_API_KEY. Requests go to POST https://ydc-index.io/v1/search with
the key in the X-API-Key header. Without a key, You.com's free MCP profile at
https://api.you.com/mcp/free is the keyless option.
"""

import os

import requests

SEARCH_URL = "https://ydc-index.io/v1/search"
FREE_MCP_URL = "https://api.you.com/mcp/free"
USER_AGENT = "youdotcom-integration/zi-yue-1129-DATAGEN"
MAX_COUNT = 100


def _request(query: str, count: int) -> dict:
    api_key = os.environ.get("YDC_API_KEY", "").strip()
    if not api_key:
        raise ValueError(
            "YDC_API_KEY is not set. You.com search needs an API key. "
            f"Without one, use You.com's free MCP profile at {FREE_MCP_URL}."
        )
    count = max(1, min(count, MAX_COUNT))
    response = requests.post(
        SEARCH_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "X-API-Key": api_key,
        },
        json={"query": query, "count": count},
        timeout=20,
    )
    if response.status_code in (401, 403):
        raise ValueError(f"You.com rejected YDC_API_KEY (HTTP {response.status_code})")
    response.raise_for_status()
    return response.json()


def youcom_search(query: str, count: int = 5) -> str:
    """Search the web with You.com and return the top results as plain text.

    Each result is formatted as title, snippet and link, the same layout the
    google_search tool returns. Raises on network or API errors.
    """
    data = _request(query, count)
    results = data.get("results") or {}
    items = list(results.get("web") or []) + list(results.get("news") or [])
    lines = []
    for item in items[:count]:
        title = item.get("title") or "No Title"
        snippets = item.get("snippets") or []
        snippet = " ".join(snippets[:2]) or item.get("description") or "No Snippet"
        link = item.get("url") or "No Link"
        lines.append(f"{title}\n{snippet}\n{link}\n\n")
    return "".join(lines)
