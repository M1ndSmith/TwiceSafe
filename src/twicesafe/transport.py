"""stdio subprocess transport: start, stop, kill, restart, and JSON-RPC lines."""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from collections.abc import Mapping, Sequence
from typing import Any

from twicesafe.isolate import container_name_from_command, kill_container

DEFAULT_INHERITED_ENV_VARS = (
    (
        "APPDATA",
        "COMSPEC",
        "HOMEDRIVE",
        "HOMEPATH",
        "LOCALAPPDATA",
        "PATH",
        "PATHEXT",
        "PROCESSOR_ARCHITECTURE",
        "PROGRAMDATA",
        "PROGRAMFILES",
        "PROGRAMFILES(X86)",
        "PROGRAMW6432",
        "SYSTEMDRIVE",
        "SYSTEMROOT",
        "TEMP",
        "USERNAME",
        "USERPROFILE",
        "WINDIR",
    )
    if sys.platform == "win32"
    else ("HOME", "LOGNAME", "PATH", "SHELL", "TERM", "USER")
)

_STOP_TIMEOUT = 5.0
_KILL_TIMEOUT = 5.0
_STDIN_CLOSE_TIMEOUT = 1.0


def merged_environment(overrides: Mapping[str, str]) -> dict[str, str]:
    env: dict[str, str] = {}
    for name in DEFAULT_INHERITED_ENV_VARS:
        value = os.environ.get(name)
        if value is not None:
            env[name] = value
    env.update(overrides)
    return env


class StdioTransport:
    def __init__(self, command: Sequence[str], env: Mapping[str, str]) -> None:
        if not command:
            raise ValueError("server command is empty")
        self._command = list(command)
        self._env = dict(env)
        self._process: asyncio.subprocess.Process | None = None
        self._reader_task: asyncio.Task[None] | None = None
        self._stderr_task: asyncio.Task[None] | None = None
        self._incoming: asyncio.Queue[dict[str, Any] | BaseException] = asyncio.Queue()
        self._write_lock = asyncio.Lock()

    @property
    def pid(self) -> int | None:
        if self._process is None:
            return None
        return self._process.pid

    async def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("transport already started")
        self._kill_named_container()
        self._incoming = asyncio.Queue()
        kwargs: dict[str, Any] = {
            "stdin": asyncio.subprocess.PIPE,
            "stdout": asyncio.subprocess.PIPE,
            "stderr": asyncio.subprocess.PIPE,
            "env": merged_environment(self._env),
        }
        if sys.platform != "win32":
            kwargs["start_new_session"] = True
        self._process = await asyncio.create_subprocess_exec(*self._command, **kwargs)
        self._reader_task = asyncio.create_task(self._read_stdout())
        self._stderr_task = asyncio.create_task(self._drain_stderr())

    async def send(self, message: Mapping[str, Any]) -> None:
        process = self._require_process()
        if process.stdin is None:
            raise RuntimeError("server stdin is closed")
        line = json.dumps(dict(message), separators=(",", ":")) + "\n"
        async with self._write_lock:
            process.stdin.write(line.encode("utf-8"))
            await process.stdin.drain()

    async def receive(self) -> dict[str, Any]:
        item = await self._incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item

    async def stop(self) -> None:
        process = self._process
        if process is None:
            self._kill_named_container()
            return
        if process.stdin is not None:
            process.stdin.close()
            try:
                await asyncio.wait_for(
                    process.stdin.wait_closed(),
                    timeout=_STDIN_CLOSE_TIMEOUT,
                )
            except (TimeoutError, BrokenPipeError, ConnectionResetError):
                pass
        try:
            await asyncio.wait_for(process.wait(), timeout=_STOP_TIMEOUT)
        except TimeoutError:
            await self._terminate_tree(process)
        self._kill_named_container()
        try:
            await asyncio.wait_for(process.wait(), timeout=_KILL_TIMEOUT)
        except TimeoutError:
            await self._kill_tree(process)
        await self._finish_reader()
        self._process = None

    async def kill(self) -> None:
        process = self._process
        if process is None:
            self._kill_named_container()
            return
        await self._kill_tree(process)
        self._kill_named_container()
        try:
            await asyncio.wait_for(process.wait(), timeout=_KILL_TIMEOUT)
        except TimeoutError:
            pass
        await self._finish_reader()
        self._process = None

    async def restart(self) -> None:
        await self.kill()
        await self.start()

    async def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            await self._incoming.put(RuntimeError("server stdout is missing"))
            return
        try:
            while True:
                raw = await process.stdout.readline()
                if not raw:
                    await self._incoming.put(ConnectionError("server stdout closed"))
                    return
                line = raw.decode("utf-8").strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError as exc:
                    await self._incoming.put(exc)
                    return
                if not isinstance(message, dict):
                    await self._incoming.put(RuntimeError("JSON-RPC message is not an object"))
                    return
                await self._incoming.put(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._incoming.put(exc)

    async def _drain_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        try:
            while True:
                chunk = await process.stderr.read(4096)
                if not chunk:
                    return
        except asyncio.CancelledError:
            raise
        except Exception:
            return

    async def _finish_reader(self) -> None:
        for attr in ("_reader_task", "_stderr_task"):
            task = getattr(self, attr)
            setattr(self, attr, None)
            if task is not None:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    def _require_process(self) -> asyncio.subprocess.Process:
        if self._process is None:
            raise RuntimeError("transport is not started")
        return self._process

    async def _terminate_tree(self, process: asyncio.subprocess.Process) -> None:
        if sys.platform == "win32":
            process.terminate()
        else:
            self._signal_group(process.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(process.wait(), timeout=_KILL_TIMEOUT)
        except TimeoutError:
            await self._kill_tree(process)

    async def _kill_tree(self, process: asyncio.subprocess.Process) -> None:
        if process.returncode is not None:
            return
        if sys.platform == "win32":
            process.kill()
        else:
            self._signal_group(process.pid, signal.SIGKILL)

    def _signal_group(self, pid: int, sig: signal.Signals) -> None:
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return

    def _kill_named_container(self) -> None:
        name = container_name_from_command(self._command)
        if name is not None:
            kill_container(name)
