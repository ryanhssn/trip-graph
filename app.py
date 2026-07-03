"""CLI entry point: describe a trip, get a markdown itinerary.

The graph pauses at human_review_node via interrupt(). This loop handles
that: it runs the graph until it pauses, shows the itinerary, reads input,
then resumes with the user's feedback. Repeats until the graph finishes.
"""

from __future__ import annotations

import sys
import time
import uuid

from dotenv import load_dotenv
from langgraph.types import Command

from trip_graph.graph import build_graph


def _show_interrupt(payload: dict) -> None:
    """Print whatever human_review_node surfaced via interrupt()."""
    if payload.get("warnings"):
        print("\nWarnings:", *payload["warnings"], sep="\n  ")
    if payload.get("itinerary"):
        print("\n--- Current itinerary ---")
        for day in payload["itinerary"]["days"]:
            print(f"\nDay {day['day_number']}")
            for act in day["activities"]:
                print(f"  [{act['time_block']}] {act['name']} ({act['area']}, ${act['est_cost']:.0f})")
    print("\n" + payload.get("message", "Approve or request changes."))


def main() -> None:
    load_dotenv()  # read .env before any client is built

    if len(sys.argv) > 1:
        request = " ".join(sys.argv[1:])
    else:
        request = input("Describe your trip: ").strip()

    if not request:
        print("No trip description given.", file=sys.stderr)
        raise SystemExit(1)

    graph = build_graph()
    # Each trip gets a unique thread_id so sessions don't collide.
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}

    result = None
    inputs = {"raw_request": request}

    while True:
        node_start = time.time()
        for event in graph.stream(inputs, config, stream_mode="updates"):
            # event = {node_name: output_dict} for each node that just finished
            for node_name in event:
                elapsed = time.time() - node_start
                print(f"  [{node_name}] done ({elapsed:.1f}s)")
                node_start = time.time()
            # keep last full state for final output
        result = graph.get_state(config).values

        # Check if the graph is paused at an interrupt.
        state = graph.get_state(config)
        if not state.next:
            break

        # Find the interrupt payload from human_review_node and show it.
        for task in state.tasks:
            if hasattr(task, "interrupts") and task.interrupts:
                _show_interrupt(task.interrupts[0].value)
                break

        feedback = input("\nYour response: ").strip()
        # Resume the graph, passing the user's feedback as interrupt()'s return value.
        inputs = Command(resume=feedback)

    if result and result.get("final_markdown"):
        print("\n" + result["final_markdown"])


if __name__ == "__main__":
    main()
