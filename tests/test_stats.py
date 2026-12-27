"""Wilson interval and duplication-rate helpers."""

from __future__ import annotations

from twicesafe.stats import duplication_summary, wilson_interval


def test_wilson_interval_known_values() -> None:
    low, high = wilson_interval(0, 20)
    assert 0.0 <= low < high <= 1.0
    assert high < 0.2
    low_half, high_half = wilson_interval(10, 20)
    assert low_half < 0.5 < high_half


def test_zero_duplicates_are_an_upper_bound() -> None:
    summary = duplication_summary(duplicated=0, trials=20)
    assert summary.rate == 0.0
    assert summary.upper_bound_only is True
    assert summary.high > 0.0
    assert "not proof of safety" in summary.note.lower()


def test_positive_duplicates_are_not_only_an_upper_bound() -> None:
    summary = duplication_summary(duplicated=5, trials=20)
    assert summary.rate == 0.25
    assert summary.upper_bound_only is False
    assert summary.low < summary.rate < summary.high
