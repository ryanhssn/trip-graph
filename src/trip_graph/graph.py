"""Assemble the nodes into a runnable graph."""                                                            

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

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


def build_graph():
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

    # Fan-out: intake -> each research node, so the three run in parallel.
    # Fan-in: each research node -> planner, so planner runs once, after all
    # three finish (LangGraph waits on every incoming edge).
    for node in RESEARCH_NODES:
        builder.add_edge('intake', node)
        builder.add_edge(node, 'planner')

    builder.add_edge('planner', 'critic')

    # Critic: loop back to planner to fix, or hand off to human when done.
    # route_after_critic -> "planner" (still fixing) or "human_review" (ready).
    builder.add_conditional_edges('critic', route_after_critic, ['planner', 'human_review'])

    # Human review: interrupt() pauses here. On resume, route by approval.
    # route_after_human_review -> "finalize" (approved) or "planner" (revise days).
    builder.add_conditional_edges('human_review', route_after_human_review, ['finalize', 'planner'])

    builder.add_edge('finalize', END)

    # interrupt() requires a checkpointer to save state when the graph pauses.
    # MemorySaver keeps state in RAM (lost on restart). SqliteSaver persists to disk.
    return builder.compile(checkpointer=MemorySaver())