"""human_review_node: pause for human feedback, parse which days to revise.

interrupt() freezes the graph here and surfaces the itinerary to the caller.
On resume, the return value of interrupt() is whatever the user typed.
Empty / approval words -> days_to_revise=[] -> routes to finalize.
Specific feedback -> parse affected day numbers -> routes back to planner.
"""

from __future__ import annotations

from langchain_anthropic import ChatAnthropic
from langgraph.types import interrupt
from pydantic import BaseModel, Field

from trip_graph.state import TripState

APPROVAL_WORDS = {"approve", "approved", "ok", "okay", "yes", "looks good", "good", "done", "lgtm"}
PARSER_MODEL = "claude-haiku-4-5-20251001"


class _ParsedFeedback(BaseModel):
    affected_days: list[int] = Field(
        description="Day numbers the user wants changed. Empty if approving."
    )


def _parse_affected_days(feedback: str, num_days: int) -> list[int]:
    # TODO: tune this prompt. It should handle: "day 3 is too packed",
    # "days 2 and 4 have too many museums", "the last day", "all days", etc.
    llm = ChatAnthropic(model=PARSER_MODEL, temperature=0)
    parser = llm.with_structured_output(_ParsedFeedback)
    result = parser.invoke([
        (
            "system",
            f"The trip has {num_days} days (numbered 1-{num_days}). "
            "Extract which day numbers the user wants revised. "
            "If they mention 'all days' return all numbers. "
            "If unclear, return all days.",
        ),
        ("human", feedback),
    ])
    # Clamp to valid day numbers.
    return [d for d in result.affected_days if 1 <= d <= num_days]


def human_review_node(state: TripState) -> dict:
    constraints = state["constraints"]
    assert constraints is not None

    itinerary = state.get("itinerary")
    # Serialize Pydantic model to plain dict before passing to interrupt() so
    # the checkpointer doesn't need to deserialize registered types.
    feedback: str = interrupt({
        "itinerary": itinerary.model_dump() if itinerary else None,
        "warnings": state.get("warnings", []),
        "message": "Type 'approve' to finalise, or describe what to change (e.g. 'day 3 is too packed').",
    })

    if feedback.strip().lower() in APPROVAL_WORDS:
        return {"human_feedback": feedback, "days_to_revise": []}

    days = _parse_affected_days(feedback, constraints.num_days)
    return {"human_feedback": feedback, "days_to_revise": days}


def route_after_human_review(state: TripState) -> str:
    """Approved (empty days_to_revise) -> finalize. Feedback -> planner."""
    if not state.get("days_to_revise"):
        return "finalize"
    return "planner"
