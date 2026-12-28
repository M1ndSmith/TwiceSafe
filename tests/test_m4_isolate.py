"""Public servers run in Docker with no network unless the adapter lists needs."""

from __future__ import annotations

from pathlib import Path

from twicesafe.isolate import container_name, isolate_command, kill_container


def test_isolate_command_defaults_to_no_network(tmp_path: Path) -> None:
    command = isolate_command(
        ["mcp-server-filesystem", str(tmp_path)],
        image="twicesafe-m4:local",
        work_dir=tmp_path,
        name="twicesafe-test",
    )
    assert command[:3] == ["docker", "run", "--rm"]
    assert "-i" in command
    assert "--network" in command
    assert command[command.index("--network") + 1] == "none"
    assert "--name" in command
    assert command[command.index("--name") + 1] == "twicesafe-test"
    mount = f"{tmp_path}:{tmp_path}"
    assert mount in command
    assert command[-2:] == ["mcp-server-filesystem", str(tmp_path)]


def test_isolate_command_allows_listed_network(tmp_path: Path) -> None:
    command = isolate_command(
        ["server"],
        image="twicesafe-m4:local",
        work_dir=tmp_path,
        name="twicesafe-net",
        network=["bridge"],
    )
    assert command[command.index("--network") + 1] == "bridge"


def test_container_name_is_stable_for_a_work_dir(tmp_path: Path) -> None:
    first = container_name(tmp_path)
    second = container_name(tmp_path)
    assert first == second
    assert first.startswith("twicesafe-")


async def test_kill_container_stops_named_container() -> None:
    name = "twicesafe-m4-kill-test"
    kill_container(name)
    import subprocess

    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "--network",
            "none",
            "redis:7-alpine",
            "sleep",
            "30",
        ],
        check=True,
        capture_output=True,
    )
    kill_container(name)
    listed = subprocess.run(
        ["docker", "ps", "-q", "-f", f"name=^{name}$"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert listed.stdout.strip() == ""
