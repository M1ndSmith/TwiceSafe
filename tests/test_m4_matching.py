"""Effect matching uses expected_match fields, with title as a fallback."""

from __future__ import annotations

from twicesafe.oracle import Effect
from twicesafe.scenarios import matching_effects


def test_matching_effects_accepts_title_string() -> None:
    effects = [
        Effect(key="1", data={"title": "repeat-delivery"}),
        Effect(key="2", data={"title": "other"}),
    ]
    matched = matching_effects(effects, "repeat-delivery")
    assert [effect.key for effect in matched] == ["1"]


def test_matching_effects_requires_every_expected_field() -> None:
    effects = [
        Effect(key="1", data={"marker": "repeat-delivery", "kind": "commit"}),
        Effect(key="2", data={"marker": "repeat-delivery", "kind": "branch"}),
        Effect(key="3", data={"marker": "other", "kind": "commit"}),
    ]
    matched = matching_effects(
        effects,
        {"marker": "repeat-delivery", "kind": "commit"},
    )
    assert [effect.key for effect in matched] == ["1"]
