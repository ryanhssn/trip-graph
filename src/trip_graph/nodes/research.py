"""Research fan-out: three nodes search the web in parallel.

Each writes its own state key (attractions / food / logistics) so parallel
writes never collide. On total search failure a node degrades: empty findings
plus a message appended to the shared `warnings` key (which has the `add`
reducer, so concurrent appends accumulate).
"""

from __future__ import annotations

from trip_graph.state import TripState
from trip_graph.tools.search import tavily_search


def _research(key: str, query: str) -> dict:
    try:
        return {key: tavily_search(query)}
    except Exception as error:  # noqa: BLE001 - already retried inside the tool
        return {key: [], "warnings": [f"{key} research failed: {error}"]}


def attractions_research(state: TripState) -> dict:
    c = state["constraints"]
    interests = ", ".join(c.interests) if c.interests else "general sightseeing"
    query = f"best attractions and things to do in {c.destination} for {interests}"
    if c.dealbreakers:
        query += f", excluding {', '.join(c.dealbreakers)}"
    return _research("attractions", query)


def food_research(state: TripState) -> dict:
    c = state["constraints"]
    query = f"best restaurants, street food and local dishes in {c.destination}"
    return _research("food", query)


def logistics_research(state: TripState) -> dict:
    c = state["constraints"]
    query = f"getting around {c.destination}: neighborhoods, public transport, day-trip tips"
    return _research("logistics", query)
