"""Tests for human_review routing and feedback parsing.

route_after_human_review is a pure function — no mock needed.
_parse_affected_days calls an LLM — we mock ChatAnthropic so tests stay fast.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from trip_graph.nodes.human_review import _parse_affected_days, route_after_human_review


# ── routing ───────────────────────────────────────────────────────────────────

def test_route_empty_days_to_revise_goes_to_finalize():
    assert route_after_human_review({"days_to_revise": []}) == "finalize"


def test_route_with_days_goes_to_planner():
    assert route_after_human_review({"days_to_revise": [3]}) == "planner"


def test_route_missing_key_goes_to_finalize():
    assert route_after_human_review({}) == "finalize"


# ── feedback parsing ──────────────────────────────────────────────────────────

def _mock_llm(days: list[int]):
    """Return a mock LLM chain that resolves to _ParsedFeedback(affected_days=days)."""
    verdict = MagicMock()
    verdict.affected_days = days
    chain = MagicMock()
    chain.invoke.return_value = verdict
    llm = MagicMock()
    llm.with_structured_output.return_value = chain
    return llm


@patch("trip_graph.nodes.human_review.ChatAnthropic")
def test_parse_single_day(mock_cls):
    mock_cls.return_value = _mock_llm([3])
    result = _parse_affected_days("day 3 is too packed", num_days=5)
    assert result == [3]


@patch("trip_graph.nodes.human_review.ChatAnthropic")
def test_parse_multiple_days(mock_cls):
    mock_cls.return_value = _mock_llm([2, 4])
    result = _parse_affected_days("days 2 and 4 have too many museums", num_days=5)
    assert result == [2, 4]


@patch("trip_graph.nodes.human_review.ChatAnthropic")
def test_parse_clamps_invalid_day_numbers(mock_cls):
    # LLM hallucinates day 0 and day 99 — both out of range for a 5-day trip.
    mock_cls.return_value = _mock_llm([0, 3, 99])
    result = _parse_affected_days("something unclear", num_days=5)
    assert result == [3]
