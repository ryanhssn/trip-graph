"""finalize_node: render the itinerary as clean markdown with cost totals."""

from __future__ import annotations

from trip_graph.state import Itinerary, TripConstraints, TripState


def _render(constraints: TripConstraints, itinerary: Itinerary) -> str:
    lines: list[str] = [f"# {constraints.num_days}-Day Trip to {constraints.destination}", ""]
    grand_total = 0.0
    for day in itinerary.days:
        lines.append(f"## Day {day.day_number}")
        subtotal = 0.0
        for act in day.activities:
            lines.append(
                f"- **{act.time_block.title()}** — {act.name} "
                f"({act.area}, ~${act.est_cost:.0f}, {act.est_duration:.1f}h)"
            )
            subtotal += act.est_cost
        lines.append(f"- _Day subtotal: ${subtotal:.0f}_")
        lines.append("")
        grand_total += subtotal

    cur = constraints.budget_currency
    lines.append(f"**Total estimated cost: {grand_total:.0f} {cur}**")
    if constraints.budget is not None:
        lines.append(f"_Budget: {constraints.budget:.0f} {cur}_")
    return "\n".join(lines)


def finalize_node(state: TripState) -> dict:
    constraints = state["constraints"]
    itinerary = state["itinerary"]
    assert constraints is not None and itinerary is not None
    return {"final_markdown": _render(constraints, itinerary)}
