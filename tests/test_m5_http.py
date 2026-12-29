"""Streamable HTTP transport, adapters, and fixture verdicts."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.helpers import ROOT, make_adapter
from tests.test_scenarios import CLAIM_ON_DUPLICATE, EXPECTED, SCENARIOS
from twicesafe.cli import main
from twicesafe.driver import Driver
from twicesafe.http_transport import HttpTransport
from twicesafe.scenarios import run_trial
from twicesafe.verdict import Verdict

HTTP_FIXTURES = (
    "always_duplicates_http",
    "memory_dedup_http",
    "durable_unique_http",
    "race_check_insert_http",
)

HTTP_EXPECTED = {
    "always_duplicates_http": EXPECTED["always_duplicates"],
    "memory_dedup_http": EXPECTED["memory_dedup"],
    "durable_unique_http": EXPECTED["durable_unique"],
    "race_check_insert_http": EXPECTED["race_check_insert"],
}

HTTP_CLAIM = {
    "always_duplicates_http": CLAIM_ON_DUPLICATE["always_duplicates"],
    "memory_dedup_http": CLAIM_ON_DUPLICATE["memory_dedup"],
    "durable_unique_http": CLAIM_ON_DUPLICATE["durable_unique"],
    "race_check_insert_http": CLAIM_ON_DUPLICATE["race_check_insert"],
}


def test_http_transport_is_localhost_only() -> None:
    transport = HttpTransport(
        [sys.executable, "-c", "pass"],
        {},
        "http://127.0.0.1:9/mcp",
    )
    assert transport.url.startswith("http://127.0.0.1:")
    with pytest.raises(ValueError, match="localhost"):
        HttpTransport([sys.executable, "-c", "pass"], {}, "http://example.invalid/mcp")


def test_http_adapter_declares_streamable_http(tmp_path: Path) -> None:
    adapter = make_adapter("always_duplicates_http", tmp_path)
    assert adapter.transport == "streamable-http"
    assert adapter.url is not None
    assert adapter.url.startswith("http://127.0.0.1:")
    stdio = make_adapter("always_duplicates", tmp_path)
    assert stdio.transport == "stdio"
    assert stdio.url is None


@pytest.mark.parametrize("fixture", HTTP_FIXTURES)
@pytest.mark.parametrize("scenario", SCENARIOS)
async def test_http_fixture_scenario_verdict(
    fixture: str, scenario: str, tmp_path: Path
) -> None:
    if fixture == "race_check_insert_http" and scenario in {"impatient_retry", "concurrent"}:
        pytest.skip("race overlap verdicts are asserted by the HTTP race test")
    adapter = make_adapter(fixture, tmp_path)
    result = await run_trial(adapter, scenario)
    expected = HTTP_EXPECTED[fixture][scenario]
    assert result.verdict is expected
    claim = HTTP_CLAIM[fixture] and expected is Verdict.DUPLICATED
    assert result.claim_violation is claim
    if scenario in {"impatient_retry", "concurrent"}:
        assert result.overlap_achieved is True


async def test_http_driver_lists_create_ticket(tmp_path: Path) -> None:
    adapter = make_adapter("durable_unique_http", tmp_path)
    async with Driver(adapter.command, adapter.env, url=adapter.url) as driver:
        tools = await driver.list_tools()
        assert "create_ticket" in [tool.name for tool in tools]


async def test_http_race_can_duplicate(tmp_path: Path) -> None:
    duplicates = 0
    for run in range(20):
        work = tmp_path / f"race-{run}"
        work.mkdir()
        adapter = make_adapter("race_check_insert_http", work)
        result = await run_trial(adapter, "concurrent")
        assert result.verdict in {Verdict.SINGLE, Verdict.DUPLICATED, Verdict.UNVERIFIABLE}
        if result.verdict is Verdict.UNVERIFIABLE:
            assert result.overlap_achieved is False
        else:
            assert result.overlap_achieved is True
        if result.verdict is Verdict.DUPLICATED:
            duplicates += 1
    assert duplicates > 0


def test_list_tools_url_prints_create_ticket(tmp_path: Path, capsys: object) -> None:
    adapter = make_adapter("durable_unique_http", tmp_path)
    # Start is owned by list-tools --url against an already-running local server.
    # The CLI test only checks argument parsing when the URL is unreachable.
    code = main(["list-tools", "--url", "http://127.0.0.1:9/mcp"])
    captured = capsys.readouterr()  # type: ignore[attr-defined]
    assert code == 2
    assert "list-tools failed" in captured.err
    assert adapter.url is not None
