"""Assemble the nodes into a runnable graph."""                                                            

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from trip_graph.nodes.critic import critic_node, route_after_critic
from trip_graph.nodes.finalize import finalize_node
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
    builder.add_node('finalize', finalize_node)

    builder.add_edge(START, 'intake')

    # Fan-out: intake -> each research node, so the three run in parallel.
    # Fan-in: each research node -> planner, so planner runs once, after all
    # three finish (LangGraph waits on every incoming edge).
    for node in RESEARCH_NODES:
        builder.add_edge('intake', node)
        builder.add_edge(node, 'planner')

    builder.add_edge('planner', 'critic')

    # Conditional edge: critic's verdict picks the next node by name.
    # route_after_critic(state) -> "planner" (revise) or "finalize" (done).
    builder.add_conditional_edges('critic', route_after_critic, ['planner', 'finalize'])

    builder.add_edge('finalize', END)

    return builder.compile()