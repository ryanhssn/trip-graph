"""Assemble the nodes into a runnable graph."""                                                            

from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from trip_graph.nodes.finalize import finalize_node
from trip_graph.nodes.intake import intake_node
from trip_graph.nodes.planner import planner_node
from trip_graph.state import TripState

def build_graph():
    builder = StateGraph(TripState)
    builder.add_node('intake', intake_node)
    builder.add_node('planner', planner_node)
    builder.add_node('finalize', finalize_node)

    # Static, linear flow for now. Conditional edges (critic loop, human review) can be added later.

    builder.add_edge(START, 'intake')
    builder.add_edge('intake', 'planner')
    builder.add_edge('planner', 'finalize')
    builder.add_edge('finalize', END)

    return builder.compile()