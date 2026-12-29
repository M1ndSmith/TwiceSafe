"""@idempotent store: replay, conflict, crash window, and expiry."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.helpers import make_adapter
from twicesafe.idempotent import IdempotencyConflict, SqliteIdempotencyStore, idempotent
from twicesafe.scenarios import run_trial
from twicesafe.verdict import Verdict


def test_same_key_and_arguments_replays_without_second_effect(tmp_path: Path) -> None:
    store = SqliteIdempotencyStore(tmp_path / "keys.db")
    calls = {"n": 0}

    @idempotent(store, key_arg="key")
    def write(title: str, key: str) -> dict[str, str]:
        calls["n"] += 1
        return {"title": title, "n": str(calls["n"])}

    first = write("repeat-delivery", key="k1")
    second = write("repeat-delivery", key="k1")
    assert first == second
    assert calls["n"] == 1


def test_same_key_different_arguments_is_rejected(tmp_path: Path) -> None:
    store = SqliteIdempotencyStore(tmp_path / "keys.db")

    @idempotent(store, key_arg="key")
    def write(title: str, key: str) -> dict[str, str]:
        return {"title": title}

    write("one", key="k1")
    with pytest.raises(IdempotencyConflict):
        write("two", key="k1")


def test_crash_after_effect_before_record_may_repeat(tmp_path: Path) -> None:
    store = SqliteIdempotencyStore(tmp_path / "keys.db", crash_before_record=True)
    calls = {"n": 0}

    @idempotent(store, key_arg="key")
    def write(title: str, key: str) -> dict[str, str]:
        calls["n"] += 1
        return {"title": title}

    with pytest.raises(RuntimeError, match="crash before record"):
        write("repeat-delivery", key="k1")
    store.crash_before_record = False
    result = write("repeat-delivery", key="k1")
    assert result == {"title": "repeat-delivery"}
    assert calls["n"] == 2


def test_expired_key_runs_again(tmp_path: Path) -> None:
    now = {"t": 1000.0}
    store = SqliteIdempotencyStore(
        tmp_path / "keys.db",
        ttl_seconds=10,
        clock=lambda: now["t"],
    )
    calls = {"n": 0}

    @idempotent(store, key_arg="key")
    def write(title: str, key: str) -> dict[str, str]:
        calls["n"] += 1
        return {"title": title, "n": str(calls["n"])}

    first = write("repeat-delivery", key="k1")
    now["t"] = 1011.0
    second = write("repeat-delivery", key="k1")
    assert first["n"] == "1"
    assert second["n"] == "2"
    assert calls["n"] == 2


async def test_keyed_fixture_without_key_may_duplicate(tmp_path: Path) -> None:
    adapter = make_adapter("keyed_idempotent", tmp_path)
    result = await run_trial(adapter, "lost_reply")
    assert result.verdict is Verdict.DUPLICATED
    assert result.claim_violation is False


async def test_keyed_fixture_with_same_key_stays_single(tmp_path: Path) -> None:
    adapter = make_adapter("keyed_idempotent", tmp_path)
    keyed = adapter.__class__(
        name=adapter.name,
        command=adapter.command,
        env=adapter.env,
        tool=adapter.tool,
        arguments={**adapter.arguments, "idempotency_key": "same-key"},
        oracle=adapter.oracle,
        expected_title=adapter.expected_title,
        expected_count=adapter.expected_count,
        idempotent_hint=adapter.idempotent_hint,
        idempotency_key_arg=adapter.idempotency_key_arg,
        key_honoured=True,
        expected_match=adapter.expected_match,
        transport=adapter.transport,
        url=adapter.url,
    )
    result = await run_trial(keyed, "lost_reply")
    assert result.verdict is Verdict.SINGLE
    assert result.claim_violation is False
