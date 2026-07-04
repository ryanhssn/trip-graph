"""Streamlit UI for trip-graph.

Streamlit reruns this entire script on every user interaction. Local variables
reset each rerun — only st.session_state persists. We use it to track which
phase the graph is in: idle -> running -> interrupted -> done.
"""

from __future__ import annotations

import sqlite3
import time
import uuid

MAX_FREE_RUNS = 2

import pydeck as pdk
import requests
import streamlit as st
from dotenv import load_dotenv
from geopy.geocoders import Nominatim
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from trip_graph.graph import TRIP_SERDE, build_graph

DB_PATH = "tripgraph.db"

load_dotenv()

# ── page config ────────────────────────────────────────────────────────────────
st.set_page_config(page_title="Trip Graph", page_icon="ᯓ ✈︎", layout="centered")

# ── session state defaults ─────────────────────────────────────────────────────
defaults = {
    "phase": "idle",          # idle | running | interrupted | done
    "thread_id": None,
    "request": "",
    "feedback": None,
    "interrupt_payload": None,
    "final_markdown": None,
    "graph": None,
    "city_image_url": None,
    "geocoded_points": None,
    "destination": None,
    "runs_used": 0,
    "user_api_key": "",
    "last_error": None,
}
for key, val in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = val

# Build graph once per session with a persistent SQLite checkpointer.
if st.session_state.graph is None:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    checkpointer = SqliteSaver(conn, serde=TRIP_SERDE)
    st.session_state.graph = build_graph(checkpointer=checkpointer)

graph = st.session_state.graph


# ── city image ─────────────────────────────────────────────────────────────────
def _fetch_city_image(destination: str) -> str | None:
    """Fetch city photo from Wikipedia — free, no API key.
    Wikipedia requires a User-Agent or it returns an empty body.
    thumbnail URLs contain /NNNpx-; we rewrite to 1200px for a proper banner.
    """
    import re
    try:
        resp = requests.get(
            f"https://en.wikipedia.org/api/rest_v1/page/summary/{destination}",
            timeout=5,
            headers={"User-Agent": "trip-graph/1.0"},
        )
        data = resp.json()
        url = (data.get("originalimage") or data.get("thumbnail") or {}).get("source")
        if url and "/thumb/" in url:
            url = re.sub(r"/\d+px-", "/1200px-", url)
        return url
    except Exception:
        return None


# ── geocoding ──────────────────────────────────────────────────────────────────

# Day colours for map pins (RGBA).
_DAY_COLORS = [
    [255, 99, 99, 200],    # red
    [99, 149, 237, 200],   # blue
    [50, 205, 99, 200],    # green
    [255, 165, 50, 200],   # orange
    [186, 85, 211, 200],   # purple
    [64, 224, 208, 200],   # teal
    [255, 99, 180, 200],   # pink
]


def _geocode_activities(itinerary_dict: dict, destination: str) -> list[dict]:
    """Geocode each unique area and return a list of map-ready dicts."""
    geolocator = Nominatim(user_agent="trip-graph-1.0")
    cache: dict[str, tuple[float, float] | None] = {}
    points: list[dict] = []

    for day in itinerary_dict.get("days", []):
        day_num = day["day_number"]
        color = _DAY_COLORS[(day_num - 1) % len(_DAY_COLORS)]
        for act in day.get("activities", []):
            area = act["area"]
            if area not in cache:
                try:
                    loc = geolocator.geocode(f"{area}, {destination}", timeout=5)
                    cache[area] = (loc.latitude, loc.longitude) if loc else None
                    time.sleep(1.1)  # Nominatim rate-limit: 1 req/s
                except Exception:
                    cache[area] = None
            coords = cache[area]
            if coords:
                points.append({
                    "lat": coords[0],
                    "lon": coords[1],
                    "name": act["name"],
                    "area": area,
                    "day": f"Day {day_num}",
                    "color": color,
                })
    return points


def _render_map(points: list[dict]) -> None:
    if not points:
        return
    lats = [p["lat"] for p in points]
    lons = [p["lon"] for p in points]
    layer = pdk.Layer(
        "ScatterplotLayer",
        data=points,
        get_position=["lon", "lat"],
        get_color="color",
        get_radius=60,
        pickable=True,
    )
    view = pdk.ViewState(
        latitude=sum(lats) / len(lats),
        longitude=sum(lons) / len(lons),
        zoom=12,
        pitch=30,
    )
    st.pydeck_chart(
        pdk.Deck(
            layers=[layer],
            initial_view_state=view,
            tooltip={"text": "{name}\n📍 {area} · {day}"},
        # TODO: satellite view — needs Mapbox/MapTiler token
        map_style="https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json",
        )
    )


# ── helpers ────────────────────────────────────────────────────────────────────
def _render_itinerary(itinerary_dict: dict) -> None:
    for day in itinerary_dict.get("days", []):
        with st.expander(f"Day {day['day_number']}", expanded=True):
            for act in day.get("activities", []):
                st.markdown(
                    f"**{act['time_block'].title()}** — {act['name']}  \n"
                    f"✺ {act['area']} &nbsp;|&nbsp; "
                    f"✺ ~${act['est_cost']:.0f} &nbsp;|&nbsp; "
                    f"✺ {act['est_duration']:.1f}h"
                )


def _run_graph(inputs) -> None:
    """Stream the graph, update progress, detect interrupt or completion."""
    configurable = {"thread_id": st.session_state.thread_id}
    if st.session_state.user_api_key:
        configurable["api_key"] = st.session_state.user_api_key
    config = {"configurable": configurable}

    with st.status("Planning your trip...", expanded=True) as status:
        active: dict[str, tuple] = {}

        try:
            for event_type, event_data in graph.stream(
                inputs, config, stream_mode=["updates", "messages"]
            ):
                if event_type == "messages":
                    chunk, metadata = event_data
                    node = metadata.get("langgraph_node", "")
                    if node:
                        if node not in active:
                            ph = st.empty()
                            ph.markdown(f"⟳ **{node}** &nbsp; _working..._")
                            active[node] = (ph, time.time())
                        else:
                            ph, t0 = active[node]
                            ph.markdown(f"⟳ **{node}** &nbsp; _{time.time() - t0:.1f}s..._")

                elif event_type == "updates":
                    for node_name in event_data:
                        if node_name in active:
                            ph, t0 = active.pop(node_name)
                            ph.markdown(f"✓ **{node_name}** ({time.time() - t0:.1f}s)")
                        else:
                            st.write(f"✓ **{node_name}**")

        except Exception as exc:
            status.update(label="Something went wrong", state="error")
            msg = str(exc)
            if "authentication" in msg.lower() or "api_key" in msg.lower() or "401" in msg:
                msg = "Invalid API key. Check your Anthropic key and try again."
            st.session_state.last_error = msg
            st.session_state.phase = "idle"
            st.session_state.runs_used = max(0, st.session_state.runs_used - 1)
            return

        state = graph.get_state(config)
        error = state.values.get("error_message")
        if error:
            status.update(label="Couldn't plan that trip", state="error")
            st.session_state.last_error = error
            st.session_state.phase = "idle"
            st.session_state.runs_used = max(0, st.session_state.runs_used - 1)
            return
        constraints = state.values.get("constraints")

        if state.next:
            for task in state.tasks:
                if hasattr(task, "interrupts") and task.interrupts:
                    st.session_state.interrupt_payload = task.interrupts[0].value
                    break

            # Fetch city image + geocode once per trip.
            if constraints and not st.session_state.city_image_url:
                dest = constraints.destination
                st.session_state.destination = dest
                st.write("✺ Fetching city image...")
                st.session_state.city_image_url = _fetch_city_image(dest)
                itinerary = st.session_state.interrupt_payload.get("itinerary")
                if itinerary:
                    st.write("✺ Geocoding locations...")
                    st.session_state.geocoded_points = _geocode_activities(itinerary, dest)

            st.session_state.phase = "interrupted"
            status.update(label="Ready for your review", state="complete")
        else:
            st.session_state.final_markdown = state.values.get("final_markdown")
            st.session_state.phase = "done"
            status.update(label="Trip planned!", state="complete")


# ── phase: idle ────────────────────────────────────────────────────────────────
if st.session_state.phase == "idle":
    st.title("ᯓ ✈︎ Trip Graph")
    st.caption("Describe your trip — the agent researches, plans, and self-checks it.")

    if st.session_state.last_error:
        st.error(st.session_state.last_error)
        st.session_state.last_error = None

    capped = (
        st.session_state.runs_used >= MAX_FREE_RUNS
        and not st.session_state.user_api_key
    )

    if capped:
        st.info(f"You've used your {MAX_FREE_RUNS} free runs. Add your own Anthropic API key to keep going.")
        with st.form("api_key_form"):
            key = st.text_input("Anthropic API key", type="password", placeholder="sk-ant-...")
            unlocked = st.form_submit_button("Unlock →", use_container_width=True)
        if unlocked and key.strip().startswith("sk-"):
            st.session_state.user_api_key = key.strip()
            st.rerun()
    else:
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
            st.session_state.runs_used += 1
            st.session_state.phase = "running"
            st.rerun()

# ── phase: running ─────────────────────────────────────────────────────────────
elif st.session_state.phase == "running":
    st.title("ᯓ ✈︎ Trip Graph")
    st.caption("Describe your trip — the agent researches, plans, and self-checks it.")

    if st.session_state.feedback is not None:
        inputs = Command(resume=st.session_state.feedback)
        st.session_state.feedback = None
    else:
        inputs = {"raw_request": st.session_state.request}

    _run_graph(inputs)
    st.rerun()

# ── phase: interrupted (human review) ─────────────────────────────────────────
elif st.session_state.phase == "interrupted":
    # City hero image as banner.
    if st.session_state.city_image_url:
        st.image(st.session_state.city_image_url, use_container_width=True)

    dest = st.session_state.destination or "Your Trip"
    st.title(f"ᯓ ✈︎ {dest}")

    payload = st.session_state.interrupt_payload or {}

    if payload.get("warnings"):
        for w in payload["warnings"]:
            st.warning(w)

    if payload.get("itinerary"):
        st.subheader("Your itinerary")
        _render_itinerary(payload["itinerary"])

    # Map of activity locations.
    if st.session_state.geocoded_points:
        st.subheader("Map")
        _render_map(st.session_state.geocoded_points)

    st.divider()
    st.markdown(payload.get("message", "Approve or describe what to change."))

    with st.form("feedback_form"):
        feedback = st.text_input(
            "Your response",
            placeholder="approve  /  day 3 is too packed  /  add more food stops on day 2",
        )
        col1, col2 = st.columns(2)
        approved = col1.form_submit_button("✅ Approve", use_container_width=True)
        revised = col2.form_submit_button("✺ Request changes", use_container_width=True)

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
    if st.session_state.city_image_url:
        st.image(st.session_state.city_image_url, use_container_width=True)

    dest = st.session_state.destination or "Your Trip"
    st.title(f"ᯓ ✈︎ {dest}")

    if st.session_state.final_markdown:
        st.success("Your trip is ready!")
        st.markdown(st.session_state.final_markdown)

    if st.button("Plan another trip", use_container_width=True):
        preserve = {
            "runs_used": st.session_state.runs_used,
            "user_api_key": st.session_state.user_api_key,
        }
        for key in defaults:
            st.session_state[key] = defaults[key]
        st.session_state.update(preserve)
        st.session_state.graph = None
        st.rerun()
