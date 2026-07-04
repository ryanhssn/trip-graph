"""Assemble the nodes into a runnable graph."""                                                            

from __future__ import annotations

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph

# Explicitly register our Pydantic state types so the checkpointer doesn't
# emit "Deserializing unregistered type" warnings. SAFE_MSGPACK_TYPES (datetime,
# UUID, LangChain messages, etc.) are always allowed; this list only extends it.
try:
    TRIP_SERDE = JsonPlusSerializer(
        allowed_msgpack_modules=[
            ("trip_graph.state", "TripConstraints"),
            ("trip_graph.state", "Finding"),
            ("trip_graph.state", "Itinerary"),
        ]
    )
except TypeError:
    TRIP_SERDE = JsonPlusSerializer()

from trip_graph.nodes.critic import critic_node, route_after_critic
from trip_graph.nodes.finalize import finalize_node
from trip_graph.nodes.human_review import human_review_node, route_after_human_review
from trip_graph.nodes.intake import intake_node
from trip_graph.nodes.planner import planner_node
from trip_graph.nodes.research import (
    attractions_research,
    food_research,
    logistics_research,
)
from trip_graph.state import TripState

# Node *names* (strings) — edges reference nodes by the name given to
# add_node, not by the function object.
RESEARCH_NODES = (
    "attractions_research",
    "food_research",
    "logistics_research",
)


def route_after_intake(state: TripState) -> list[str] | str:
    """Route to research fan-out on valid input, or END on error."""
    if state.get("error_message"):
        return END
    return list(RESEARCH_NODES)


def build_graph(checkpointer: BaseCheckpointSaver | None = None):
    builder = StateGraph(TripState)
    builder.add_node('intake', intake_node)
    builder.add_node('attractions_research', attractions_research)
    builder.add_node('food_research', food_research)
    builder.add_node('logistics_research', logistics_research)
    builder.add_node('planner', planner_node)
    builder.add_node('critic', critic_node)
    builder.add_node('human_review', human_review_node)
    builder.add_node('finalize', finalize_node)

    builder.add_edge(START, 'intake')

    # intake fans out to research if valid, or terminates to END on error.
    # Fan-in: each research node -> planner runs once after all three finish.
    builder.add_conditional_edges('intake', route_after_intake)
    for node in RESEARCH_NODES:
        builder.add_edge(node, 'planner')

    builder.add_edge('planner', 'critic')

    # Critic: loop back to planner to fix, or hand off to human when done.
    # route_after_critic -> "planner" (still fixing) or "human_review" (ready).
    builder.add_conditional_edges('critic', route_after_critic, ['planner', 'human_review'])

    # Human review: interrupt() pauses here. On resume, route by approval.
    # route_after_human_review -> "finalize" (approved) or "planner" (revise days).
    builder.add_conditional_edges('human_review', route_after_human_review, ['finalize', 'planner'])

    builder.add_edge('finalize', END)

    # interrupt() requires a checkpointer. Caller passes SqliteSaver for
    # persistence; tests pass MemorySaver; None falls back to MemorySaver.
    return builder.compile(checkpointer=checkpointer or MemorySaver(serde=TRIP_SERDE))