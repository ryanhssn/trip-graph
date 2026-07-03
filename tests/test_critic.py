"""Tests for critic_node: deterministic checks and routing.

No LLM calls here — _budget_check, _pace_check, and route_after_critic are
pure functions that take data and return results. Fast, free, deterministic.
"""

from __future__ import annotations

import pytest

from trip_graph.nodes.critic import (
    MAX_LOOPS,
    _budget_check,
    _pace_check,
    route_after_critic,
)
from trip_graph.state import Activity, Day, Itinerary, TripConstraints


# ── fixtures ──────────────────────────────────────────────────────────────────

def _constraints(**kwargs) -> TripConstraints:
    defaults = dict(destination="Tokyo", num_days=2, budget_usd=200.0, pace="medium")
    return TripConstraints(**{**defaults, **kwargs})


def _itinerary(*day_specs: list[tuple[float, float]]) -> Itinerary:
    """Build an itinerary from (cost, duration) pairs per day."""
    days = []
    for i, specs in enumerate(day_specs, start=1):
        activities = [
            Activity(
                name=f"act {j}",
                area="Central",
                est_cost=cost,
                est_duration=duration,
                time_block="morning",
            )
            for j, (cost, duration) in enumerate(specs, start=1)
        ]
        days.append(Day(day_number=i, activities=activities))
    return Itinerary(days=days)


# ── budget check ──────────────────────────────────────────────────────────────

def test_budget_check_passes_when_within():
    c = _constraints(budget_usd=200.0)
    it = _itinerary([(50.0, 2.0), (50.0, 2.0)])  # total $100
    assert _budget_check(c, it) == []


def test_budget_check_fails_when_over():
    c = _constraints(budget_usd=80.0)
    it = _itinerary([(50.0, 2.0), (50.0, 2.0)])  # total $100 > $80
    complaints = _budget_check(c, it)
    assert len(complaints) == 1
    assert "budget" in complaints[0].lower()


def test_budget_check_skips_when_no_budget():
    c = _constraints(budget_usd=None)
    it = _itinerary([(9999.0, 2.0)])
    assert _budget_check(c, it) == []


# ── pace check ────────────────────────────────────────────────────────────────

def test_pace_check_passes_medium_under_limit():
    c = _constraints(pace="medium")  # limit = 8h
    it = _itinerary([(40.0, 3.0), (30.0, 2.0)])  # 5h total
    assert _pace_check(c, it) == []


def test_pace_check_flags_day_over_limit():
    c = _constraints(pace="relaxed")  # limit = 5h
    it = _itinerary([(40.0, 3.0), (30.0, 3.0)])  # 6h > 5h
    complaints = _pace_check(c, it)
    assert len(complaints) == 1
    assert "day 1" in complaints[0].lower()


def test_pace_check_flags_multiple_days():
    c = _constraints(pace="relaxed", num_days=2)  # limit = 5h
    it = _itinerary(
        [(40.0, 3.0), (30.0, 3.0)],   # day 1: 6h — over
        [(40.0, 3.0), (30.0, 3.0)],   # day 2: 6h — over
    )
    assert len(_pace_check(c, it)) == 2


# ── routing ───────────────────────────────────────────────────────────────────

def test_route_no_complaints_goes_to_human_review():
    state = {"critic_feedback": [], "loop_count": 1}
    assert route_after_critic(state) == "human_review"


def test_route_complaints_within_loops_goes_to_planner():
    state = {"critic_feedback": ["too expensive"], "loop_count": 1}
    assert route_after_critic(state) == "planner"


def test_route_complaints_at_max_loops_goes_to_human_review():
    state = {"critic_feedback": ["too expensive"], "loop_count": MAX_LOOPS}
    assert route_after_critic(state) == "human_review"


def test_route_missing_feedback_key_goes_to_human_review():
    # State where critic_feedback hasn't been set yet.
    assert route_after_critic({}) == "human_review"
