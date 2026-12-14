"""Optional keyless web search and extraction through WebRouter."""

from typing import Any

_router: Any = None


def _get_router() -> Any:
    global _router
    if _router is None:
        from web_router import WebRouter

        # Use only keyless backends; never pick up provider keys from the environment.
        _router = WebRouter(use_environment=False)
    return _router


def webrouter_search(query: str, max_results: int = 5) -> str:
    """Search the web with WebRouter. Needs no API key or browser driver.

    Returns the title, snippet and URL of each result, like `google_search`.
    """
    try:
        response = _get_router().search(query, max_results=max_results)
    except Exception as e:
        return f"Error: {e}"
    results = []
    for result in response.results[:max_results]:
        snippet = result.description or result.content or "No Snippet"
        results.append(f"{result.title or 'No Title'}\n{snippet}\n{result.url}")
    return "\n\n".join(results) if results else "No results found"


def _extract_page(url: str) -> str:
    response = _get_router().extract(url)
    if response.documents and response.documents[0].content:
        return response.documents[0].content
    if response.failures:
        raise ValueError(response.failures[0].error)
    raise ValueError("WebRouter did not return webpage content")


def webrouter_extract(urls: list[str]) -> str:
    """Extract webpage text with WebRouter. Needs no API key.

    Pages come back in input order. A URL that fails becomes
    `Error: <url>: <reason>`, so only those URLs need a retry.
    """
    pages = []
    for url in urls:
        try:
            pages.append(_extract_page(url))
        except Exception as e:
            pages.append(f"Error: {url}: {e}")
    return "\n\n".join(pages)
