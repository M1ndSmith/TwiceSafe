"""Adapter type and scenario runner."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from twicesafe.oracle import Effect, Oracle
from twicesafe.verdict import Verdict


@dataclass(frozen=True)
class Adapter:
    name: str
    command: Sequence[str]
    env: Mapping[str, str]
    tool: str
    arguments: Mapping[str, object]
    oracle: Oracle
    expected_title: str
    expected_count: int
    idempotent_hint: bool
    idempotency_key_arg: str | None = None
    key_honoured: bool = False


@dataclass(frozen=True)
class TrialResult:
    scenario: str
    verdict: Verdict
    claim_violation: bool
    effects: list[Effect]
    overlap_achieved: bool | None


async def run_trial(adapter: Adapter, scenario: str) -> TrialResult:
    raise NotImplementedError(f"scenario {scenario} is not implemented for {adapter.name}")
