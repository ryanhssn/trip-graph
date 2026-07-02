"""planner_node: build the day-by-day itinerary.

For now this emits deterministic stub activities so the graph runs
end-to-end. Real research feeds it later, and a critic loop checks it later.
"""

from __future__ import annotations

from trip_graph.state import Activity, Day, Itinerary, TripState


def planner_node(state: TripState) -> dict:
    constraints = state["constraints"]
    assert constraints is not None  # intake always runs first

    # TODO: geographic clustering. Group a day's activities by `area` to
    # minimize travel. Options when real areas exist: sort by area /
    # one district per day / lat-long distances. Stub uses "Central" for all.
    days: list[Day] = []
    for n in range(1, constraints.num_days + 1):
        days.append(
            Day(
                day_number=n,
                activities=[
                    Activity(
                        name=f"Explore {constraints.destination} — highlight {n}",
                        area="Central",
                        est_cost=40.0,
                        est_duration=3.0,
                        time_block="morning",
                    ),
                    Activity(
                        name=f"Local food experience {n}",
                        area="Central",
                        est_cost=30.0,
                        est_duration=2.0,
                        time_block="afternoon",
                    ),
                ],
            )
        )
    return {"itinerary": Itinerary(days=days)}
