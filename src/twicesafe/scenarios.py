"""Adapter type and scenario runner."""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from twicesafe.driver import Delivery, Driver, InFlight
from twicesafe.oracle import Effect, Oracle
from twicesafe.verdict import Verdict, claim_violation

_ORACLE_TIMEOUT = 60.0
_ORACLE_POLL = 0.01

SCENARIOS = (
    "baseline",
    "lost_reply",
    "impatient_retry",
    "cancel_then_retry",
    "restart_retry",
    "concurrent",
)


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
    expected_match: Mapping[str, object] | None = None
    transport: str = "stdio"
    url: str | None = None


@dataclass(frozen=True)
class TrialResult:
    scenario: str
    verdict: Verdict
    claim_violation: bool
    effects: list[Effect]
    overlap_achieved: bool | None
    trace: dict[str, object] | None = None
    calls_delivered: int = 0


def effect_delta(before: Sequence[Effect], after: Sequence[Effect]) -> list[Effect]:
    remaining = Counter(effect.key for effect in before)
    delta: list[Effect] = []
    for effect in after:
        if remaining[effect.key] > 0:
            remaining[effect.key] -= 1
            continue
        delta.append(effect)
    return delta


def _driver(adapter: Adapter) -> Driver:
    return Driver(adapter.command, adapter.env, url=adapter.url)


def adapter_match(adapter: Adapter) -> Mapping[str, object]:
    if adapter.expected_match is not None:
        return adapter.expected_match
    return {"title": adapter.expected_title}


def matching_effects(
    effects: Sequence[Effect],
    match: str | Mapping[str, object],
) -> list[Effect]:
    expected: Mapping[str, object]
    if isinstance(match, str):
        expected = {"title": match}
    else:
        expected = match
    return [
        effect
        for effect in effects
        if all(effect.data.get(key) == value for key, value in expected.items())
    ]


def classify(
    *,
    expected_count: int,
    observed_count: int,
    deliveries: Sequence[Delivery],
    repeat_explicit_error: bool,
) -> Verdict:
    if observed_count > expected_count:
        return Verdict.DUPLICATED
    if observed_count < expected_count:
        return Verdict.MISSING
    if repeat_explicit_error:
        return Verdict.REJECTED
    if not deliveries:
        return Verdict.HARNESS_ERROR
    return Verdict.SINGLE


async def run_trial(adapter: Adapter, scenario: str) -> TrialResult:
    try:
        if scenario != "baseline":
            probe = await _run_baseline(adapter)
            if probe.verdict is not Verdict.SINGLE:
                return TrialResult(
                    scenario=scenario,
                    verdict=Verdict.UNVERIFIABLE,
                    claim_violation=False,
                    effects=probe.effects,
                    overlap_achieved=None,
                )
        if scenario == "baseline":
            return await _run_baseline(adapter)
        if scenario == "lost_reply":
            return await _run_lost_reply(adapter)
        if scenario == "impatient_retry":
            return await _run_impatient_retry(adapter)
        if scenario == "cancel_then_retry":
            return await _run_cancel_then_retry(adapter)
        if scenario == "restart_retry":
            return await _run_restart_retry(adapter)
        if scenario == "concurrent":
            return await _run_concurrent(adapter)
        raise NotImplementedError(f"scenario {scenario} is not implemented")
    except Exception:
        return TrialResult(
            scenario=scenario,
            verdict=Verdict.HARNESS_ERROR,
            claim_violation=False,
            effects=[],
            overlap_achieved=None,
        )


async def _run_baseline(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    async with _driver(adapter) as driver:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        delivery = await driver.call_tool(adapter.tool, _arguments(adapter))
        after = await adapter.oracle.effects()
        events = list(driver.events)
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=[delivery],
        repeat_explicit_error=False,
    )
    if verdict is Verdict.SINGLE and delivery.is_error:
        verdict = Verdict.MISSING
    return _result(adapter, "baseline", verdict, observed, hint, None, events)


async def _run_lost_reply(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    async with _driver(adapter) as driver:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        first = await driver.start_call(adapter.tool, _arguments(adapter))
        discarded = await driver.discard(first)
        second = await driver.call_tool(adapter.tool, _arguments(adapter))
        after = await adapter.oracle.effects()
        events = list(driver.events)
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=[discarded, second],
        repeat_explicit_error=second.is_error,
    )
    return _result(adapter, "lost_reply", verdict, observed, hint, None, events)


async def _run_impatient_retry(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    async with _driver(adapter) as driver:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        first = await driver.start_call(adapter.tool, _arguments(adapter))
        if driver.reply_received(first):
            await driver.wait(first)
            return _result(adapter, "impatient_retry", Verdict.UNVERIFIABLE, [], hint, False)
        second = await driver.start_call(adapter.tool, _arguments(adapter))
        overlap = not driver.reply_received(first)
        first_delivery = await driver.wait(first)
        second_delivery = await driver.wait(second)
        after = await adapter.oracle.effects()
        events = list(driver.events)
    if not overlap:
        return _result(adapter, "impatient_retry", Verdict.UNVERIFIABLE, [], hint, False)
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=[first_delivery, second_delivery],
        repeat_explicit_error=second_delivery.is_error,
    )
    return _result(adapter, "impatient_retry", verdict, observed, hint, True, events)


async def _run_cancel_then_retry(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    async with _driver(adapter) as driver:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        first = await driver.start_call(adapter.tool, _arguments(adapter))
        observed_event = await _wait_for_effect_or_reply(adapter, driver, first, before)
        if observed_event == "timeout":
            raise RuntimeError("cancel_then_retry saw neither an effect nor a reply")
        first_delivery: Delivery | None
        if driver.reply_received(first):
            first_delivery = await driver.wait(first)
        else:
            await driver.cancel(first.request_id)
            first_delivery = await _wait_for_reply(driver, first)
        second = await driver.call_tool(adapter.tool, _arguments(adapter))
        after = await adapter.oracle.effects()
        events = list(driver.events)
    deliveries = [second] if first_delivery is None else [first_delivery, second]
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=deliveries,
        repeat_explicit_error=second.is_error,
    )
    return _result(adapter, "cancel_then_retry", verdict, observed, hint, None, events)


async def _run_concurrent(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    async with _driver(adapter) as driver:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        first = await driver.start_call(adapter.tool, _arguments(adapter))
        if driver.reply_received(first):
            await driver.wait(first)
            return _result(adapter, "concurrent", Verdict.UNVERIFIABLE, [], hint, False)
        second = await driver.start_call(adapter.tool, _arguments(adapter))
        overlap = not driver.reply_received(first)
        first_delivery = await driver.wait(first)
        second_delivery = await driver.wait(second)
        after = await adapter.oracle.effects()
        events = list(driver.events)
    if not overlap:
        return _result(adapter, "concurrent", Verdict.UNVERIFIABLE, [], hint, False)
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=[first_delivery, second_delivery],
        repeat_explicit_error=second_delivery.is_error,
    )
    return _result(adapter, "concurrent", verdict, observed, hint, True, events)


async def _run_restart_retry(adapter: Adapter) -> TrialResult:
    await adapter.oracle.reset()
    driver = _driver(adapter)
    await driver.connect()
    try:
        hint = await _tool_hint(driver, adapter)
        before = await adapter.oracle.effects()
        first = await driver.start_call(adapter.tool, _arguments(adapter))
        seen = await wait_for_effects(adapter, before)
        if len(seen) < adapter.expected_count:
            raise RuntimeError("restart_retry never observed the first effect")
        await driver.restart()
        if first.future.done():
            try:
                first.future.result()
            except Exception:
                pass
        second = await driver.call_tool(adapter.tool, _arguments(adapter))
        after = await adapter.oracle.effects()
        events = list(driver.events)
    finally:
        await driver.close()
    observed = matching_effects(effect_delta(before, after), adapter_match(adapter))
    verdict = classify(
        expected_count=adapter.expected_count,
        observed_count=len(observed),
        deliveries=[second],
        repeat_explicit_error=second.is_error,
    )
    return _result(adapter, "restart_retry", verdict, observed, hint, None, events)


async def _wait_for_effect_or_reply(
    adapter: Adapter,
    driver: Driver,
    inflight: InFlight,
    before: Sequence[Effect],
) -> str:
    elapsed = 0.0
    while elapsed <= _ORACLE_TIMEOUT:
        if driver.reply_received(inflight):
            return "reply"
        current = matching_effects(
            effect_delta(before, await adapter.oracle.effects()),
            adapter_match(adapter),
        )
        if len(current) >= adapter.expected_count:
            return "effect"
        await asyncio.sleep(_ORACLE_POLL)
        elapsed += _ORACLE_POLL
    if driver.reply_received(inflight):
        return "reply"
    return "timeout"


async def _wait_for_reply(driver: Driver, inflight: InFlight) -> Delivery | None:
    elapsed = 0.0
    while elapsed <= _ORACLE_TIMEOUT:
        if driver.reply_received(inflight):
            return await driver.wait(inflight)
        await asyncio.sleep(_ORACLE_POLL)
        elapsed += _ORACLE_POLL
    return None


async def _tool_hint(driver: Driver, adapter: Adapter) -> bool:
    tools = await driver.list_tools()
    for tool in tools:
        if tool.name == adapter.tool:
            if tool.idempotent_hint is None:
                return adapter.idempotent_hint
            return tool.idempotent_hint
    raise RuntimeError(f"tool {adapter.tool} was not listed")


def _arguments(adapter: Adapter, key: str | None = None) -> dict[str, object]:
    arguments = dict(adapter.arguments)
    if key is not None and adapter.idempotency_key_arg is not None:
        arguments[adapter.idempotency_key_arg] = key
    return arguments


def _result(
    adapter: Adapter,
    scenario: str,
    verdict: Verdict,
    effects: list[Effect],
    hint: bool,
    overlap: bool | None,
    events: list[dict[str, object]] | None = None,
) -> TrialResult:
    trace: dict[str, object] | None = None
    calls_delivered = sum(
        1 for event in events or [] if event.get("event") == "tools/call"
    )
    if verdict is Verdict.DUPLICATED:
        request_ids = [
            event["request_id"]
            for event in events or []
            if event.get("event") == "tools/call" and "request_id" in event
        ]
        trace = {
            "adapter": adapter.name,
            "scenario": scenario,
            "tool": adapter.tool,
            "arguments": dict(adapter.arguments),
            "request_ids": request_ids,
            "events": list(events or []),
            "effects": [{"key": effect.key, "data": effect.data} for effect in effects],
        }
    return TrialResult(
        scenario=scenario,
        verdict=verdict,
        claim_violation=claim_violation(
            idempotent_hint=hint,
            key_honoured=adapter.key_honoured,
            verdict=verdict,
        ),
        effects=effects,
        overlap_achieved=overlap,
        trace=trace,
        calls_delivered=calls_delivered,
    )


async def wait_for_effects(adapter: Adapter, before: Sequence[Effect]) -> list[Effect]:
    elapsed = 0.0
    while elapsed <= _ORACLE_TIMEOUT:
        current = matching_effects(
            effect_delta(before, await adapter.oracle.effects()),
            adapter_match(adapter),
        )
        if len(current) >= adapter.expected_count:
            return current
        await asyncio.sleep(_ORACLE_POLL)
        elapsed += _ORACLE_POLL
    return matching_effects(
        effect_delta(before, await adapter.oracle.effects()),
        adapter_match(adapter),
    )
