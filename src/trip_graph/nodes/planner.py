"""planner_node: build (or partially revise) the day-by-day itinerary.

Full plan: builds all days from research findings.
Partial revision: when days_to_revise is set (human said "day 3 is too packed"),
only those days are re-generated; the rest of the itinerary is kept as-is.
"""

from __future__ import annotations

import json

from langchain_anthropic import ChatAnthropic
from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from trip_graph.state import Day, Itinerary, TripConstraints, TripState

PLANNER_MODEL = "claude-sonnet-4-6"


class _PlanOutput(BaseModel):
    days: list[Day]


def _build_prompt(
    constraints: TripConstraints,
    research_context: str,
    days_to_plan: list[int],
    existing_itinerary: Itinerary | None,
    human_feedback: str | None,
    critic_feedback: list[str] | None = None,
) -> str:
    parts = [
        f"Destination: {constraints.destination}",
        f"Days to plan: {days_to_plan}",
        f"Budget: {str(constraints.budget) + ' ' + constraints.budget_currency if constraints.budget else 'not specified'}",
        f"Pace: {constraints.pace}",
        f"Interests: {', '.join(constraints.interests) or 'general'}",
        f"Dealbreakers: {', '.join(constraints.dealbreakers) or 'none'}",
        "",
        "Research findings:",
        research_context,
    ]
    if human_feedback and existing_itinerary:
        kept = [d for d in existing_itinerary.days if d.day_number not in days_to_plan]
        parts += [
            "",
            f"Human feedback: {human_feedback}",
            f"Days kept unchanged: {[d.day_number for d in kept]}",
            "Only re-plan the days listed above. Address the feedback.",
        ]

    if critic_feedback:
        parts += [
            "",
            "Previous plan was rejected. Specific issues to fix:",
            *[f"- {c}" for c in critic_feedback],
            "Address each issue in this revision.",
        ]

    # TODO: geographic clustering prompt. Ask the model to group each day's
    # activities by area to minimise travel. E.g. "keep all morning/afternoon
    # activities in the same neighbourhood where possible."
    parts += [
        "",
        "Plan ONLY the days listed in 'Days to plan'. Return them as a list of Day objects.",
        "Each day: 2-4 activities across morning/afternoon/evening time blocks.",
        "Use real named places from the research. Vary areas across days.",
        "For food interests: recommend actual restaurants, cafes, and street food spots — "
        "NOT cooking classes or food workshops unless the user explicitly asked for them.",
    ]
    if constraints.dealbreakers:
        parts.append(
            f"HARD CONSTRAINT: Never include activities matching dealbreakers "
            f"({', '.join(constraints.dealbreakers)}) — not by name, category, or type. "
            "Replace with food spots, markets, parks, or neighbourhoods instead."
        )
    return "\n".join(parts)


def _research_context(state: TripState) -> str:
    sections: list[str] = []
    for key, label in [("attractions", "Attractions"), ("food", "Food"), ("logistics", "Logistics")]:
        findings = state.get(key) or []
        if findings:
            snippets = "\n".join(f"- {f.title}: {f.snippet[:120]}" for f in findings[:5])
            sections.append(f"{label}:\n{snippets}")
    return "\n\n".join(sections) or "No research available."


def planner_node(state: TripState, config: RunnableConfig) -> dict:
    constraints = state["constraints"]
    assert constraints is not None

    existing = state.get("itinerary")
    days_to_revise = state.get("days_to_revise") or []
    human_feedback = state.get("human_feedback")
    critic_feedback = state.get("critic_feedback") or []

    # Full plan on first run; partial revision when human flagged specific days.
    days_to_plan = days_to_revise if days_to_revise else list(range(1, constraints.num_days + 1))

    prompt = _build_prompt(
        constraints=constraints,
        research_context=_research_context(state),
        days_to_plan=days_to_plan,
        existing_itinerary=existing,
        human_feedback=human_feedback,
        critic_feedback=critic_feedback,
    )

    api_key = config.get("configurable", {}).get("api_key")
    llm = ChatAnthropic(model=PLANNER_MODEL, temperature=0.3, **({"api_key": api_key} if api_key else {}))
    planner = llm.with_structured_output(_PlanOutput)
    result = planner.invoke([
        ("system", "You are an expert travel planner. Output only the requested days."),
        ("human", prompt),
    ])

    if existing and days_to_revise:
        # Merge: keep unchanged days, replace revised ones.
        kept = {d.day_number: d for d in existing.days if d.day_number not in days_to_revise}
        revised = {d.day_number: d for d in result.days}
        merged = sorted({**kept, **revised}.values(), key=lambda d: d.day_number)
        new_itinerary = Itinerary(days=merged)
    else:
        new_itinerary = Itinerary(days=sorted(result.days, key=lambda d: d.day_number))

    update: dict = {"itinerary": new_itinerary, "critic_feedback": []}
    if days_to_revise and human_feedback:
        # Human-initiated revision — reset so critic gets a fresh 3 attempts.
        update["loop_count"] = 0
    return update
