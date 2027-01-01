"""CLI commands: run, list-tools, and init."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from tests.helpers import HANDSHAKE_SERVER, ROOT
from twicesafe.cli import main


def test_run_requires_allow_side_effects(tmp_path: Path) -> None:
    code = main(
        [
            "run",
            str(ROOT / "adapters" / "durable_unique.py"),
            "--trials",
            "1",
            "--json",
            str(tmp_path / "out.json"),
        ]
    )
    assert code == 2
    assert not (tmp_path / "out.json").exists()


def test_run_rejects_adapter_url() -> None:
    code = main(
        [
            "run",
            "https://example.invalid/adapter.py",
            "--allow-side-effects",
            "--trials",
            "1",
        ]
    )
    assert code == 2


def test_run_durable_unique_writes_json_and_exits_zero(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    code = main(
        [
            "run",
            str(ROOT / "adapters" / "durable_unique.py"),
            "--allow-side-effects",
            "--trials",
            "1",
            "--json",
            str(out),
        ]
    )
    assert code == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["schema_version"] == 1
    assert payload["scenarios"]["baseline"]["counts"]["SINGLE"] == 1
    dumped = json.dumps(payload)
    assert "TWICESAFE_DB" not in dumped


def test_run_memory_dedup_restart_is_claim_violation(tmp_path: Path) -> None:
    out = tmp_path / "out.json"
    code = main(
        [
            "run",
            str(ROOT / "adapters" / "memory_dedup.py"),
            "--allow-side-effects",
            "--trials",
            "1",
            "--json",
            str(out),
        ]
    )
    assert code == 1
    payload = json.loads(out.read_text(encoding="utf-8"))
    restart = payload["scenarios"]["restart_retry"]["trials"][0]
    assert restart["verdict"] == "DUPLICATED"
    assert restart["claim_violation"] is True
    assert restart["trace"]["request_ids"]
    assert "env" not in restart["trace"]
    assert "calls_delivered" not in payload
    assert "calls_delivered" not in restart


def test_run_strict_fails_on_any_duplicate(tmp_path: Path) -> None:
    code = main(
        [
            "run",
            str(ROOT / "adapters" / "always_duplicates.py"),
            "--allow-side-effects",
            "--trials",
            "1",
            "--strict",
            "--json",
            str(tmp_path / "out.json"),
        ]
    )
    assert code == 1


def test_list_tools_prints_create_ticket(capsys: object) -> None:
    command = [sys.executable, str(ROOT / "fixtures" / "servers" / "durable_unique.py")]
    code = main(["list-tools", "--", *command])
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert code == 0
    assert "create_ticket" in captured.out


def test_list_tools_handshake_stub(capsys: object) -> None:
    code = main(["list-tools", "--", sys.executable, str(HANDSHAKE_SERVER)])
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert code == 0
    assert "create_ticket" in captured.out


def test_init_writes_adapter_template(tmp_path: Path, monkeypatch: object) -> None:
    monkeypatch.chdir(tmp_path)  # type: ignore[attr-defined]
    (tmp_path / "adapters").mkdir()
    code = main(["init", "demo"])
    assert code == 0
    path = tmp_path / "adapters" / "demo.py"
    text = path.read_text(encoding="utf-8")
    assert "def load(" in text
    assert "executable Python" in text or "executable" in text.lower()
