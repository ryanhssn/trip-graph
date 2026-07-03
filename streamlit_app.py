"""Streamlit UI for trip-graph.

Streamlit reruns this entire script on every user interaction. Local variables
reset each rerun — only st.session_state persists. We use it to track which
phase the graph is in: idle -> running -> interrupted -> done.
"""

from __future__ import annotations

import time
import uuid

import streamlit as st
from dotenv import load_dotenv
from langgraph.types import Command

from trip_graph.graph import build_graph

load_dotenv()

# ── page config ────────────────────────────────────────────────────────────────
st.set_page_config(page_title="Trip Graph", page_icon="ᯓ ✈︎", layout="centered")
st.title("ᯓ ✈︎ Trip Graph")
st.caption("Describe your trip — the agent researches, plans, and self-checks it.")

# ── session state defaults ─────────────────────────────────────────────────────
# All state that must survive a rerun lives here.
defaults = {
    "phase": "idle",          # idle | running | interrupted | done
    "thread_id": None,
    "request": "",
    "feedback": None,
    "interrupt_payload": None,
    "final_markdown": None,
    "graph": None,
}
for key, val in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = val

# Build graph once per session (holds the MemorySaver checkpointer).
if st.session_state.graph is None:
    st.session_state.graph = build_graph()

graph = st.session_state.graph


# ── helpers ────────────────────────────────────────────────────────────────────
def _render_itinerary(itinerary_dict: dict) -> None:
    for day in itinerary_dict.get("days", []):
        with st.expander(f"Day {day['day_number']}", expanded=True):
            for act in day.get("activities", []):
                st.markdown(
                    f"**{act['time_block'].title()}** — {act['name']}  \n"
                    f"📍 {act['area']} &nbsp;|&nbsp; "
                    f"💰 ~${act['est_cost']:.0f} &nbsp;|&nbsp; "
                    f"⏱ {act['est_duration']:.1f}h"
                )


def _run_graph(inputs) -> None:
    """Stream the graph, update progress, detect interrupt or completion."""
    config = {"configurable": {"thread_id": st.session_state.thread_id}}

    with st.status("Planning your trip...", expanded=True) as status:
        for event in graph.stream(inputs, config, stream_mode="updates"):
            for node_name, _ in event.items():
                st.write(f"✓ **{node_name}**")

        state = graph.get_state(config)

        if state.next:
            # Graph paused at interrupt — find the payload.
            for task in state.tasks:
                if hasattr(task, "interrupts") and task.interrupts:
                    st.session_state.interrupt_payload = task.interrupts[0].value
                    break
            st.session_state.phase = "interrupted"
            status.update(label="Ready for your review", state="complete")
        else:
            st.session_state.final_markdown = state.values.get("final_markdown")
            st.session_state.phase = "done"
            status.update(label="Trip planned!", state="complete")


# ── phase: idle ────────────────────────────────────────────────────────────────
if st.session_state.phase == "idle":
    with st.form("trip_form"):
        request = st.text_area(
            "Describe your trip",
            value="5 days in Tokyo, $2000 budget, love food, hate museums, medium pace",
            height=100,
        )
        submitted = st.form_submit_button("Plan my trip →", use_container_width=True)

    if submitted and request.strip():
        st.session_state.request = request.strip()
        st.session_state.thread_id = str(uuid.uuid4())
        st.session_state.phase = "running"
        st.rerun()

# ── phase: running (initial plan or resuming after feedback) ───────────────────
elif st.session_state.phase == "running":
    if st.session_state.feedback is not None:
        inputs = Command(resume=st.session_state.feedback)
        st.session_state.feedback = None
    else:
        inputs = {"raw_request": st.session_state.request}

    _run_graph(inputs)
    st.rerun()

# ── phase: interrupted (human review) ─────────────────────────────────────────
elif st.session_state.phase == "interrupted":
    payload = st.session_state.interrupt_payload or {}

    if payload.get("warnings"):
        for w in payload["warnings"]:
            st.warning(w)

    if payload.get("itinerary"):
        st.subheader("Your itinerary")
        _render_itinerary(payload["itinerary"])

    st.divider()
    st.markdown(payload.get("message", "Approve or describe what to change."))

    with st.form("feedback_form"):
        feedback = st.text_input(
            "Your response",
            placeholder="approve  /  day 3 is too packed  /  add more food stops on day 2",
        )
        col1, col2 = st.columns(2)
        approved = col1.form_submit_button("✅ Approve", use_container_width=True)
        revised = col2.form_submit_button("✏️ Request changes", use_container_width=True)

    if approved:
        st.session_state.feedback = "approve"
        st.session_state.phase = "running"
        st.rerun()

    if revised and feedback.strip():
        st.session_state.feedback = feedback.strip()
        st.session_state.phase = "running"
        st.rerun()

# ── phase: done ────────────────────────────────────────────────────────────────
elif st.session_state.phase == "done":
    if st.session_state.final_markdown:
        st.success("Your trip is ready!")
        st.markdown(st.session_state.final_markdown)

    if st.button("Plan another trip", use_container_width=True):
        for key in defaults:
            st.session_state[key] = defaults[key]
        st.session_state.graph = None  # fresh graph + checkpointer
        st.rerun()
