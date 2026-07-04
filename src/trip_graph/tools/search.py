"""Tavily web search with retry + exponential backoff.

Retry mechanics live here (the tool); graceful degradation on total failure
lives in the calling node. Raises after the last attempt so the node can
decide how to degrade.
"""

from __future__ import annotations

import os
import time

from langsmith import traceable
from tavily import TavilyClient

from trip_graph.state import Finding

MAX_ATTEMPTS = 3
BASE_DELAY_SECONDS = 1.0

@traceable(name="tavily_search")
def tavily_search(query: str, max_results: int = 5) -> list[Finding]:
    client = TavilyClient(api_key=os.environ["TAVILY_API_KEY"])
    last_error: Exception | None = None

    for attempt in range(MAX_ATTEMPTS):
        try:
            response = client.search(query=query, max_results=max_results)
            return [
                Finding(
                    title=r.get("title", ""),
                    url=r.get("url", ""),
                    snippet=r.get("content", "")[:300].rsplit(" ", 1)[0],
                )
                for r in response.get("results", [])
            ]
        except Exception as error:  # noqa: BLE001 - retry on any transport error
            last_error = error
            if attempt < MAX_ATTEMPTS - 1:
                # Exponential backoff: 1s, 2s, 4s ...
                time.sleep(BASE_DELAY_SECONDS * (2**attempt))

    raise RuntimeError(f"Tavily search failed after {MAX_ATTEMPTS} attempts: {last_error}")
