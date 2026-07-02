"""intake_node: parse the raw request into a validated TripConstraints."""

from __future__ import annotations

from langchain_anthropic import ChatAnthropic

from trip_graph.state import TripConstraints, TripState

DEFAULT_MODEL = "claude-haiku-4-5-20251001"

_SYSTEM = (
    "You extract structured trip constraints from a traveler's free-text request. "
    "Only fill fields the user actually stated or clearly implied. "
    "If no budget is mentioned, leave it null. Do not invent dealbreakers or interests."
)


def intake_node(state: TripState) -> dict:
    # with_structured_output hands the Pydantic schema to the model as a tool,
    # so the reply is forced to match TripConstraints and is validated on parse.
    llm = ChatAnthropic(model=DEFAULT_MODEL, temperature=0)
    parser = llm.with_structured_output(TripConstraints)
    constraints = parser.invoke(
        [
            ("system", _SYSTEM),
            ("human", state["raw_request"]),
        ]
    )
    return {"constraints": constraints}
