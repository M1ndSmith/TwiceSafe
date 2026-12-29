"""Streamable HTTP transport: start a local server, then send JSON-RPC over HTTP."""

from __future__ import annotations

import asyncio
import os
import signal
import sys
from collections.abc import Mapping, Sequence
from contextlib import AsyncExitStack
from typing import Any
from urllib.parse import urlparse

from mcp.client.streamable_http import streamable_http_client
from mcp.shared.inbound import (
    MCP_METHOD_HEADER,
    MCP_NAME_HEADER,
    MCP_PROTOCOL_VERSION_HEADER,
    NAME_BEARING_METHODS,
    encode_header_value,
)
from mcp.shared.message import ClientMessageMetadata, SessionMessage
from mcp_types import jsonrpc_message_adapter

from twicesafe.transport import merged_environment

_STOP_TIMEOUT = 5.0
_KILL_TIMEOUT = 5.0
_READY_ATTEMPTS = 100
_READY_DELAY = 0.05
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_PROTOCOL_VERSION_META_KEY = "io.modelcontextprotocol/protocolVersion"


def require_localhost_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("HTTP MCP URL must use http or https")
    host = parsed.hostname or ""
    if host not in _LOCAL_HOSTS:
        raise ValueError("HTTP MCP URL must be localhost")
    if parsed.port is None:
        raise ValueError("HTTP MCP URL must include a port")
    return url


class HttpTransport:
    def __init__(self, command: Sequence[str], env: Mapping[str, str], url: str) -> None:
        self._command = list(command)
        self._env = dict(env)
        self.url = require_localhost_url(url)
        self.protocol_version: str | None = None
        self._process: asyncio.subprocess.Process | None = None
        self._stack: AsyncExitStack | None = None
        self._write_stream: Any = None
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
        if self._stack is not None:
            raise RuntimeError("transport already started")
        self._incoming = asyncio.Queue()
        self.protocol_version = None
        if self._command:
            kwargs: dict[str, Any] = {
                "stdin": asyncio.subprocess.DEVNULL,
                "stdout": asyncio.subprocess.DEVNULL,
                "stderr": asyncio.subprocess.PIPE,
                "env": merged_environment(self._env),
            }
            if sys.platform != "win32":
                kwargs["start_new_session"] = True
            self._process = await asyncio.create_subprocess_exec(*self._command, **kwargs)
            self._stderr_task = asyncio.create_task(self._drain_stderr())
        await self._wait_until_ready()
        stack = AsyncExitStack()
        streams = await stack.enter_async_context(streamable_http_client(self.url))
        self._stack = stack
        read_stream, write_stream = streams
        self._write_stream = write_stream
        self._reader_task = asyncio.create_task(self._read_http(read_stream))

    async def send(self, message: Mapping[str, Any]) -> None:
        if self._write_stream is None:
            raise RuntimeError("HTTP transport is not started")
        payload = dict(message)
        parsed = jsonrpc_message_adapter.validate_python(payload)
        headers = self._headers_for(payload)
        session_message = SessionMessage(
            parsed,
            ClientMessageMetadata(headers=headers or None),
        )
        async with self._write_lock:
            await self._write_stream.send(session_message)

    async def receive(self) -> dict[str, Any]:
        item = await self._incoming.get()
        if isinstance(item, BaseException):
            raise item
        return item

    async def stop(self) -> None:
        await self._close_http()
        process = self._process
        if process is None:
            return
        if process.returncode is None:
            await self._terminate_tree(process)
        await self._finish_stderr()
        self._process = None

    async def kill(self) -> None:
        await self._close_http()
        process = self._process
        if process is None:
            return
        await self._kill_tree(process)
        try:
            await asyncio.wait_for(process.wait(), timeout=_KILL_TIMEOUT)
        except TimeoutError:
            pass
        await self._finish_stderr()
        self._process = None

    async def restart(self) -> None:
        await self.kill()
        await self.start()

    def _headers_for(self, message: Mapping[str, Any]) -> dict[str, str]:
        headers: dict[str, str] = {}
        params = message.get("params")
        version = self.protocol_version
        if isinstance(params, dict):
            meta = params.get("_meta")
            if isinstance(meta, dict) and _PROTOCOL_VERSION_META_KEY in meta:
                version = str(meta[_PROTOCOL_VERSION_META_KEY])
                self.protocol_version = version
        if version is not None:
            headers[MCP_PROTOCOL_VERSION_HEADER] = version
        method = message.get("method")
        if isinstance(method, str):
            headers[MCP_METHOD_HEADER] = method
            name_key = NAME_BEARING_METHODS.get(method)
            if name_key is not None and isinstance(params, dict):
                name = params.get(name_key)
                if isinstance(name, str):
                    headers[MCP_NAME_HEADER] = encode_header_value(name)
        return headers

    async def _wait_until_ready(self) -> None:
        parsed = urlparse(self.url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port
        if port is None:
            raise RuntimeError("HTTP MCP URL must include a port")
        last_error: Exception | None = None
        for _ in range(_READY_ATTEMPTS):
            if self._process is not None and self._process.returncode is not None:
                raise RuntimeError("HTTP server exited before it became ready")
            try:
                reader, writer = await asyncio.open_connection(host, port)
            except OSError as exc:
                last_error = exc
                await asyncio.sleep(_READY_DELAY)
                continue
            writer.close()
            await writer.wait_closed()
            del reader
            return
        raise RuntimeError(f"HTTP server did not start: {last_error}")

    async def _read_http(self, read_stream: Any) -> None:
        try:
            while True:
                item = await read_stream.receive()
                if isinstance(item, Exception):
                    await self._incoming.put(item)
                    return
                dumped = item.message.model_dump(mode="json", by_alias=True)
                if not isinstance(dumped, dict):
                    await self._incoming.put(RuntimeError("JSON-RPC message is not an object"))
                    return
                await self._incoming.put(dumped)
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

    async def _close_http(self) -> None:
        task = self._reader_task
        self._reader_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        stack = self._stack
        self._stack = None
        self._write_stream = None
        if stack is not None:
            await stack.aclose()

    async def _finish_stderr(self) -> None:
        task = self._stderr_task
        self._stderr_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _terminate_tree(self, process: asyncio.subprocess.Process) -> None:
        if sys.platform == "win32":
            process.terminate()
        else:
            self._signal_group(process.pid, signal.SIGTERM)
        try:
            await asyncio.wait_for(process.wait(), timeout=_STOP_TIMEOUT)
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
