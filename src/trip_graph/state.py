"""Shared graph state and the Pydantic payloads it carries."""

from __future__ import annotations

from operator import add
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, Field

Pace = Literal["relaxed", "medium", "packed"]


class TripConstraints(BaseModel):
    """The user's trip request, parsed from natural language."""

    destination: str = Field(description="City or region, e.g. 'Tokyo'")
    num_days: int = Field(ge=1, description="Trip length in days")
    budget: float | None = Field(default=None, description="Budget amount if stated")
    budget_currency: str = Field(default="USD", description="Currency code: USD, GBP, EUR, JPY, INR, etc.")
    pace: Pace = Field(default="medium")
    interests: list[str] = Field(default_factory=list)
    dealbreakers: list[str] = Field(default_factory=list)


class Finding(BaseModel):
    """One web-search result kept from research."""  
    title: str
    url: str
    snippet: str

class Activity(BaseModel):
    name: str
    area: str = Field(description="Neighborhood/district, used for geographic clustering")
    est_cost: float = Field(ge=0, description="Estimated cost in USD")
    est_duration: float = Field(gt=0, description="Estimated duration in hours")
    time_block: Literal["morning", "afternoon", "evening"]


class Day(BaseModel):
    day_number: int = Field(ge=1)
    activities: list[Activity] = Field(default_factory=list)


class Itinerary(BaseModel):
    days: list[Day] = Field(default_factory=list)


# The graph's shared memory. Plain TypedDict (not a Pydantic model) so LangGraph
# can merge each node's partial return dict cheaply; the *values* it holds are
# Pydantic models, so LLM output is validated at the boundary.
#   total=False -> a node may return only the keys it changed.
#   warnings uses the `add` reducer -> writes accumulate instead of
#   overwriting (last-write-wins). Matters once slice 2 writes in parallel.
class TripState(TypedDict, total=False):
    raw_request: str
    error_message: str | None
    constraints: TripConstraints | None
    # Three research nodes write these in parallel, but each writes its OWN
    # key -> no collision -> no reducer needed. (Contrast: warning below.)
    attractions: list[Finding] | None
    food: list[Finding] | None
    logistics: list[Finding] | None
    itinerary: Itinerary | None
    # Critic loop. loop_count persists across critic->planner cycles so the
    # loop can terminate (a local var would reset every visit). Single writer
    # (critic) each cycle -> plain last-write-wins, no reducer.
    loop_count: int
    critic_feedback: list[str]
    # Human review. human_feedback = raw text the user typed. days_to_revise =
    # parsed day numbers to re-plan; empty list means the user approved.
    human_feedback: str
    days_to_revise: list[int]
    final_markdown: str
    warnings: Annotated[list[str], add]
