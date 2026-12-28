"""Run public MCP servers in Docker with a named container."""

from __future__ import annotations

import hashlib
import os
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path


def container_name(work_dir: Path) -> str:
    digest = hashlib.sha256(str(work_dir.resolve()).encode("utf-8")).hexdigest()[:12]
    return f"twicesafe-{digest}"


def isolate_command(
    command: Sequence[str],
    *,
    image: str,
    work_dir: Path,
    name: str,
    network: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
) -> list[str]:
    if not command:
        raise ValueError("server command is empty")
    resolved = work_dir.resolve()
    net = "none" if not network else str(network[0])
    wrapped = [
        "docker",
        "run",
        "--rm",
        "-i",
        "--network",
        net,
        "--name",
        name,
        "--user",
        f"{os.getuid()}:{os.getgid()}",
        "-v",
        f"{resolved}:{resolved}",
        "-w",
        str(resolved),
    ]
    for key, value in (env or {}).items():
        wrapped.extend(["-e", f"{key}={value}"])
    wrapped.append(image)
    wrapped.extend(str(part) for part in command)
    return wrapped


def kill_container(name: str) -> None:
    subprocess.run(
        ["docker", "kill", name],
        check=False,
        capture_output=True,
    )
    subprocess.run(
        ["docker", "rm", "-f", name],
        check=False,
        capture_output=True,
    )
    for _ in range(50):
        listed = subprocess.run(
            ["docker", "ps", "-aq", "-f", f"name=^{name}$"],
            check=False,
            capture_output=True,
            text=True,
        )
        if listed.stdout.strip() == "":
            return
        time.sleep(0.1)


def container_name_from_command(command: Sequence[str]) -> str | None:
    parts = [str(part) for part in command]
    if len(parts) < 2 or parts[0] != "docker" or parts[1] != "run":
        return None
    if "--name" not in parts:
        return None
    index = parts.index("--name")
    if index + 1 >= len(parts):
        return None
    return parts[index + 1]
