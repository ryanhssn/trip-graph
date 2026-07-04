"""intake_node: classify the request, then parse it into TripConstraints.

One LLM call does both: is_trip_request gates the rest of the fields.
If not a trip request, intake returns error_message and the graph routes
to END via route_after_intake in graph.py — no exceptions, no sentinels.
"""

from __future__ import annotations

from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from trip_graph.state import Pace, TripConstraints, TripState

DEFAULT_MODEL = "claude-haiku-4-5-20251001"

_SYSTEM = (
    "You parse travel planning requests into structured data. "
    "First decide: is this actually a trip planning request? "
    "If yes, extract all stated constraints. Only fill fields the user stated or clearly implied — "
    "leave budget null if not mentioned, do not invent interests or dealbreakers. "
    "Detect currency from symbols: £→GBP, €→EUR, ¥→JPY, ₹→INR, default USD. "
    "If the input is NOT a travel request, set is_trip_request=False and leave other fields empty."
)


class _IntakeResult(BaseModel):
    """Single-call classification + extraction."""

    is_trip_request: bool = Field(
        description="True only if the input is asking to plan a trip or travel itinerary."
    )
    destination: str = Field(default="", description="City or region, e.g. 'Tokyo'.")
    num_days: int = Field(default=1, ge=1, description="Trip length in days.")
    budget: float | None = Field(default=None, description="Budget amount if stated.")
    budget_currency: str = Field(default="USD", description="Currency code: USD, GBP, EUR, JPY, INR, etc.")
    pace: Pace = Field(default="medium")
    interests: list[str] = Field(default_factory=list)
    dealbreakers: list[str] = Field(default_factory=list)


def intake_node(state: TripState, config: RunnableConfig) -> dict:
    api_key = config.get("configurable", {}).get("api_key")
    llm = ChatAnthropic(model=DEFAULT_MODEL, temperature=0, **({"api_key": api_key} if api_key else {}))
    parser = llm.with_structured_output(_IntakeResult)
    result = parser.invoke([
        ("system", _SYSTEM),
        ("human", state["raw_request"]),
    ])

    if not result.is_trip_request:
        return {
            "error_message": (
                "That doesn't look like a trip request. "
                "Try: '5 days in Tokyo, $2000 budget, love food, hate museums, medium pace'"
            )
        }

    return {
        "constraints": TripConstraints(
            destination=result.destination,
            num_days=result.num_days,
            budget=result.budget,
            budget_currency=result.budget_currency,
            pace=result.pace,
            interests=result.interests,
            dealbreakers=result.dealbreakers,
        )
    }
