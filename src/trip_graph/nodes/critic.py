"""critic_node: check the itinerary, route back to planner or on to finalize.

Deterministic checks (budget, daily hours) run first and gate the LLM check:
if the cheap math already found problems, we skip the paid LLM call. The LLM
check does judgment (dealbreakers, feasibility) — Haiku is sufficient because
the prompt is tightly scoped and the deterministic checks handle the hard math.
"""

from __future__ import annotations

from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel, Field

from trip_graph.state import Itinerary, TripConstraints, TripState

CRITIC_MODEL = "claude-haiku-4-5-20251001"
MAX_LOOPS = 3

# TODO: tune these thresholds by hand. Max on-activity hours per day by pace.
PACE_MAX_HOURS = {"relaxed": 5.0, "medium": 8.0, "packed": 11.0}


class _CriticVerdict(BaseModel):
    """LLM's judgment on dealbreakers and feasibility."""

    complaints: list[str] = Field(
        default_factory=list,
        description="Specific, actionable problems. Empty if the plan is good.",
    )


def _budget_check(constraints: TripConstraints, itinerary: Itinerary) -> list[str]:
    if constraints.budget is None:
        return []
    total = sum(a.est_cost for day in itinerary.days for a in day.activities)
    if total > constraints.budget:
        cur = constraints.budget_currency
        return [f"Total cost {total:.0f} {cur} exceeds budget {constraints.budget:.0f} {cur}."]
    return []


def _pace_check(constraints: TripConstraints, itinerary: Itinerary) -> list[str]:
    limit = PACE_MAX_HOURS[constraints.pace]
    complaints: list[str] = []
    for day in itinerary.days:
        hours = sum(a.est_duration for a in day.activities)
        if hours > limit:
            complaints.append(
                f"Day {day.day_number} has {hours:.1f}h, over the {constraints.pace} "
                f"limit of {limit:.0f}h."
            )
    return complaints


def _llm_check(constraints: TripConstraints, itinerary: Itinerary, api_key: str | None = None) -> list[str]:
    llm = ChatAnthropic(model=CRITIC_MODEL, temperature=0, **({"api_key": api_key} if api_key else {}))
    critic = llm.with_structured_output(_CriticVerdict)
    verdict = critic.invoke(
        [
            (
                "system",
                "You review a travel itinerary against the user's constraints. "
                "Flag any dealbreakers that appear, and anything infeasible. "
                "Return specific complaints, or none if the plan is sound.",
            ),
            (
                "human",
                f"Constraints: {constraints.model_dump_json()}\n\n"
                f"Itinerary: {itinerary.model_dump_json()}",
            ),
        ]
    )
    return verdict.complaints


def critic_node(state: TripState, config: RunnableConfig) -> dict:
    constraints = state["constraints"]
    itinerary = state["itinerary"]
    assert constraints is not None and itinerary is not None

    loop_count = state.get("loop_count", 0) + 1

    api_key = config.get("configurable", {}).get("api_key")
    # Deterministic first; only spend an LLM call if the math is clean.
    complaints = _budget_check(constraints, itinerary) + _pace_check(constraints, itinerary)
    if not complaints:
        complaints = _llm_check(constraints, itinerary, api_key=api_key)

    update: dict = {"loop_count": loop_count, "critic_feedback": complaints}
    if complaints and loop_count >= MAX_LOOPS:
        update["warnings"] = [
            f"Proceeding after {MAX_LOOPS} critic loops with unresolved issues: "
            + "; ".join(complaints)
        ]
    return update


def route_after_critic(state: TripState) -> str:
    """Pure routing: read the verdict, name the next node.

    No complaints -> human_review (let human see it). Complaints but out of
    loops -> human_review anyway (proceed with warnings). Otherwise -> planner.
    """
    if not state.get("critic_feedback"):
        return "human_review"
    if state.get("loop_count", 0) >= MAX_LOOPS:
        return "human_review"
    return "planner"
