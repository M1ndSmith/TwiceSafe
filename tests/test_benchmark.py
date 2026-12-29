"""Independent effect counting and preregistered verdict mapping."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))

from count_effects import count_tickets, ground_truth  # noqa: E402
from score import coverage_label, detection_score, map_report  # noqa: E402


def _db(path: Path, titles: list[str]) -> None:
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        conn.executemany("INSERT INTO tickets (title) VALUES (?)", [(title,) for title in titles])
        conn.commit()


def test_count_tickets_missing_database_is_zero(tmp_path: Path) -> None:
    assert count_tickets(tmp_path / "missing.db") == 0
    assert ground_truth(0) == "missing"


def test_count_tickets_and_ground_truth(tmp_path: Path) -> None:
    one = tmp_path / "one.db"
    two = tmp_path / "two.db"
    _db(one, ["repeat-delivery"])
    _db(two, ["repeat-delivery", "repeat-delivery"])
    assert count_tickets(one) == 1
    assert count_tickets(two) == 2
    assert ground_truth(1) == "single"
    assert ground_truth(2) == "duplicated"


def test_map_twicesafe_lost_reply() -> None:
    report = {
        "scenarios": {
            "lost_reply": {
                "trials": [{"verdict": "DUPLICATED", "claim_violation": False}],
            }
        }
    }
    mapped = map_report("twicesafe", report, case="always_duplicates")
    assert mapped["reported"] == "duplicate"
    assert mapped["claim_violation"] is False


def test_map_oncecall_repeats() -> None:
    report = {
        "reports": [
            {
                "tool": "create_ticket",
                "keyless_retry": "repeats",
                "same_key_retry": "not_applicable",
                "hint_false": False,
            }
        ]
    }
    mapped = map_report("oncecall", report, case="always_duplicates")
    assert mapped["reported"] == "duplicate"


def test_map_oncecall_same_key_round() -> None:
    report = {
        "reports": [
            {
                "tool": "create_ticket",
                "keyless_retry": "repeats",
                "same_key_retry": "safe",
                "hint_false": False,
            }
        ]
    }
    mapped = map_report("oncecall", report, case="keyed_idempotent_same_key")
    assert mapped["reported"] == "no_duplicate"


def test_map_mcp_rig_verify_count() -> None:
    mapped = map_report(
        "mcp-rig",
        {"status": "failed", "observed_count": 2, "failures": ["json_path count: 2 != 1"]},
        case="always_duplicates",
    )
    assert mapped["reported"] == "duplicate"


def test_map_safesink_duplicate_on_retry() -> None:
    report = {
        "cases": [
            {
                "id": "create_ticket",
                "violations": [{"code": "AMBIGUOUS_RESULT_DUPLICATE_ON_RETRY"}],
                "inconclusive": [],
                "ambiguousResult": {"classifications": {"duplicate-on-retry": 1}},
            }
        ]
    }
    mapped = map_report("safesink", report, case="always_duplicates")
    assert mapped["reported"] == "duplicate"


def test_map_mcp_groundtruth_behavior_fails() -> None:
    report = {
        "tools": [
            {
                "tool": "create_ticket",
                "verdicts": [
                    {
                        "test": "sequential_idempotence",
                        "verdict": "NOT_APPLICABLE",
                        "observed": {"behavior": "fails"},
                    }
                ],
            }
        ]
    }
    mapped = map_report("mcp-groundtruth", report, case="always_duplicates")
    assert mapped["reported"] == "duplicate"


def test_detection_score_confusion() -> None:
    assert detection_score("duplicated", "duplicate") == "true_positive"
    assert detection_score("duplicated", "no_duplicate") == "false_negative"
    assert detection_score("single", "duplicate") == "false_positive"
    assert detection_score("single", "no_duplicate") == "true_negative"
    assert detection_score("duplicated", "inconclusive") == "inconclusive"
    assert detection_score("missing", "duplicate") == "inconclusive"


def test_coverage_label_mapping() -> None:
    assert coverage_label("duplicated", "duplicate") == "found"
    assert coverage_label("duplicated", "no_duplicate") == "missed"
    assert coverage_label("single", "no_duplicate") == "no_duplicate_to_find"
    assert coverage_label("single", "duplicate") == "false_alarm"
    assert coverage_label("duplicated", "duplicate", untestable=True) == "untestable"
    assert coverage_label("duplicated", "inconclusive") == "inconclusive"
    assert coverage_label("missing", "duplicate") == "inconclusive"


def test_map_twicesafe_restart_retry_scenario() -> None:
    report = {
        "scenarios": {
            "restart_retry": {
                "trials": [{"verdict": "DUPLICATED", "claim_violation": True}],
            }
        }
    }
    mapped = map_report("twicesafe", report, case="memory_dedup", scenario="restart_retry")
    assert mapped["reported"] == "duplicate"
    assert mapped["claim_violation"] is True


def test_map_oncecall_late_commit() -> None:
    report = {
        "reports": [
            {
                "tool": "create_ticket",
                "keyless_retry": "safe",
                "same_key_retry": "not_applicable",
                "hint_false": False,
                "fault_rounds": {"late_commit": "repeats"},
            }
        ]
    }
    mapped = map_report("oncecall", report, case="race_check_insert", scenario="late_commit")
    assert mapped["reported"] == "duplicate"


def test_map_mcp_groundtruth_concurrent_attempt() -> None:
    report = {
        "tools": [
            {
                "tool": "create_ticket",
                "verdicts": [
                    {
                        "test": "concurrent_idempotence",
                        "outcome": "VIOLATION",
                        "concurrency": {
                            "attempts": [
                                {
                                    "label": "create_ticket/two_process-1",
                                    "mode": "two_process",
                                    "diverged": True,
                                }
                            ]
                        },
                    }
                ],
            }
        ]
    }
    mapped = map_report(
        "mcp-groundtruth",
        report,
        case="memory_dedup",
        scenario="two_process",
        attempt=0,
    )
    assert mapped["reported"] == "duplicate"
    assert mapped["claim_violation"] is True
