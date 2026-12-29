"""Dual-era JSON-RPC driver with explicit request ids and process control."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import Any, Literal

from mcp_types.version import (
    HANDSHAKE_PROTOCOL_VERSIONS,
    LATEST_HANDSHAKE_VERSION,
    LATEST_MODERN_VERSION,
    MODERN_PROTOCOL_VERSIONS,
)

from twicesafe.http_transport import HttpTransport
from twicesafe.transport import StdioTransport

DISCOVER_TIMEOUT_SECONDS = 10.0
PROTOCOL_VERSION_META_KEY = "io.modelcontextprotocol/protocolVersion"
CLIENT_INFO_META_KEY = "io.modelcontextprotocol/clientInfo"
CLIENT_CAPABILITIES_META_KEY = "io.modelcontextprotocol/clientCapabilities"
UNSUPPORTED_PROTOCOL_VERSION = -32022

Era = Literal["modern", "handshake"]


@dataclass(frozen=True)
class ToolInfo:
    name: str
    idempotent_hint: bool | None


@dataclass
class Delivery:
    request_id: int
    result: dict[str, Any] | None
    error: dict[str, Any] | None
    discarded: bool = False

    @property
    def is_error(self) -> bool:
        if self.error is not None:
            return True
        if self.result is None:
            return False
        return bool(self.result.get("isError") or self.result.get("is_error"))


@dataclass
class InFlight:
    request_id: int
    future: asyncio.Future[Delivery]


class Driver:
    def __init__(
        self,
        command: Sequence[str],
        env: Mapping[str, str],
        *,
        url: str | None = None,
    ) -> None:
        if url is None:
            self._transport: StdioTransport | HttpTransport = StdioTransport(command, env)
        else:
            self._transport = HttpTransport(command, env, url)
        self._next_id = 1
        self._pending: dict[int, asyncio.Future[Delivery]] = {}
        self._dispatch_task: asyncio.Task[None] | None = None
        self.era: Era | None = None
        self.protocol_version: str | None = None
        self.events: list[dict[str, object]] = []

    async def __aenter__(self) -> Driver:
        await self.connect()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.close()

    async def connect(self) -> None:
        await self._transport.start()
        self._dispatch_task = asyncio.create_task(self._dispatch())
        await self._negotiate()

    async def close(self) -> None:
        await self._stop_dispatch()
        await self._transport.stop()
        self.era = None
        self.protocol_version = None

    async def kill(self) -> None:
        self.events.append({"event": "kill"})
        self._fail_pending(ConnectionError("server killed"))
        await self._stop_dispatch()
        await self._transport.kill()
        self.era = None
        self.protocol_version = None

    async def restart(self) -> None:
        await self.kill()
        self.events.append({"event": "restart"})
        await self.connect()

    async def list_tools(self) -> list[ToolInfo]:
        tools: list[ToolInfo] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor is not None:
                params["cursor"] = cursor
            delivery = await self.request("tools/list", params)
            if delivery.error is not None or delivery.result is None:
                raise RuntimeError(f"tools/list failed: {delivery.error}")
            raw_tools = delivery.result.get("tools", [])
            if not isinstance(raw_tools, list):
                raise RuntimeError("tools/list result is missing tools")
            for item in raw_tools:
                if not isinstance(item, dict) or "name" not in item:
                    continue
                annotations = item.get("annotations")
                hint: bool | None = None
                if isinstance(annotations, dict) and "idempotentHint" in annotations:
                    hint = bool(annotations["idempotentHint"])
                tools.append(ToolInfo(name=str(item["name"]), idempotent_hint=hint))
            next_cursor = delivery.result.get("nextCursor")
            if not next_cursor:
                return tools
            cursor = str(next_cursor)

    async def call_tool(self, name: str, arguments: Mapping[str, object]) -> Delivery:
        inflight = await self.start_call(name, arguments)
        return await self.wait(inflight)

    async def start_call(self, name: str, arguments: Mapping[str, object]) -> InFlight:
        return await self.start_request(
            "tools/call",
            {"name": name, "arguments": dict(arguments)},
        )

    def reply_received(self, inflight: InFlight) -> bool:
        return inflight.future.done()

    async def wait(self, inflight: InFlight) -> Delivery:
        return await inflight.future

    async def discard(self, inflight: InFlight) -> Delivery:
        delivery = await self.wait(inflight)
        delivery.discarded = True
        self.events.append({"event": "discard", "request_id": inflight.request_id})
        return delivery

    async def cancel(self, request_id: int, reason: str = "twicesafe cancel_then_retry") -> None:
        self.events.append({"event": "cancel", "request_id": request_id})
        await self.notify(
            "notifications/cancelled",
            {"requestId": request_id, "reason": reason},
        )
        # 2026 Streamable HTTP has no cancel notification on the wire. The SDK
        # aborts the in-flight POST, and that abort does not deliver a reply.
        if self.era == "modern" and isinstance(self._transport, HttpTransport):
            future = self._pending.pop(request_id, None)
            if future is not None and not future.done():
                future.set_result(
                    Delivery(
                        request_id=request_id,
                        result=None,
                        error={"code": 0, "message": "cancelled"},
                        discarded=True,
                    )
                )

    async def request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout: float | None = None,
        stamp: bool = True,
    ) -> Delivery:
        inflight = await self.start_request(method, params, stamp=stamp)
        if timeout is None:
            return await self.wait(inflight)
        try:
            return await asyncio.wait_for(asyncio.shield(inflight.future), timeout=timeout)
        except TimeoutError:
            inflight.future.cancel()
            self._pending.pop(inflight.request_id, None)
            raise

    async def start_request(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        stamp: bool = True,
    ) -> InFlight:
        request_id = self._allocate_id()
        payload_params = dict(params or {})
        if stamp:
            payload_params = self._stamp_params(payload_params)
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Delivery] = loop.create_future()
        self._pending[request_id] = future
        await self._transport.send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": payload_params,
            }
        )
        if method == "tools/call":
            self.events.append(
                {
                    "event": "tools/call",
                    "request_id": request_id,
                    "tool": payload_params.get("name"),
                    "arguments": payload_params.get("arguments"),
                }
            )
        return InFlight(request_id=request_id, future=future)

    async def notify(self, method: str, params: Mapping[str, Any] | None = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            payload["params"] = dict(params)
        await self._transport.send(payload)

    async def _negotiate(self) -> None:
        version = LATEST_MODERN_VERSION
        for attempt in range(2):
            try:
                delivery = await self.request(
                    "server/discover",
                    self._discover_params(version),
                    timeout=DISCOVER_TIMEOUT_SECONDS,
                    stamp=False,
                )
            except TimeoutError:
                await self._handshake()
                return
            if delivery.error is not None:
                code = delivery.error.get("code")
                supported = _supported_versions(delivery.error.get("data"))
                if code == UNSUPPORTED_PROTOCOL_VERSION:
                    mutual = [
                        item for item in MODERN_PROTOCOL_VERSIONS if item in (supported or ())
                    ]
                    if mutual and attempt == 0:
                        version = mutual[-1]
                        continue
                    if supported is not None and not any(
                        item in HANDSHAKE_PROTOCOL_VERSIONS for item in supported
                    ):
                        raise RuntimeError("server is modern-only and shares no protocol version")
                await self._handshake()
                return
            result = delivery.result or {}
            supported_versions = result.get("supportedVersions")
            if not isinstance(supported_versions, list):
                await self._handshake()
                return
            modern = [
                str(item) for item in supported_versions if str(item) in MODERN_PROTOCOL_VERSIONS
            ]
            if not modern:
                await self._handshake()
                return
            self.era = "modern"
            self.protocol_version = modern[-1]
            self._sync_transport_version()
            return
        raise RuntimeError("era negotiation failed")

    async def _handshake(self) -> None:
        delivery = await self.request(
            "initialize",
            {
                "protocolVersion": LATEST_HANDSHAKE_VERSION,
                "capabilities": {},
                "clientInfo": {"name": "twicesafe", "version": "0.0.0"},
            },
            stamp=False,
        )
        if delivery.error is not None or delivery.result is None:
            raise RuntimeError(f"initialize failed: {delivery.error}")
        version = str(delivery.result.get("protocolVersion", ""))
        if version not in HANDSHAKE_PROTOCOL_VERSIONS:
            raise RuntimeError(f"unsupported handshake protocol version: {version}")
        await self.notify("notifications/initialized")
        self.era = "handshake"
        self.protocol_version = version
        self._sync_transport_version()

    def _discover_params(self, version: str) -> dict[str, Any]:
        return {
            "_meta": {
                PROTOCOL_VERSION_META_KEY: version,
                CLIENT_INFO_META_KEY: {"name": "twicesafe", "version": "0.0.0"},
                CLIENT_CAPABILITIES_META_KEY: {},
            }
        }

    def _stamp_params(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.era != "modern" or self.protocol_version is None:
            return params
        meta = dict(params.get("_meta") or {})
        meta[PROTOCOL_VERSION_META_KEY] = self.protocol_version
        meta[CLIENT_INFO_META_KEY] = {"name": "twicesafe", "version": "0.0.0"}
        meta[CLIENT_CAPABILITIES_META_KEY] = {}
        params["_meta"] = meta
        return params

    def _sync_transport_version(self) -> None:
        if isinstance(self._transport, HttpTransport):
            self._transport.protocol_version = self.protocol_version

    def _allocate_id(self) -> int:
        request_id = self._next_id
        self._next_id += 1
        return request_id

    async def _dispatch(self) -> None:
        try:
            while True:
                message = await self._transport.receive()
                request_id = message.get("id")
                if not isinstance(request_id, int):
                    continue
                future = self._pending.pop(request_id, None)
                if future is None or future.done():
                    continue
                error = message.get("error")
                result = message.get("result")
                future.set_result(
                    Delivery(
                        request_id=request_id,
                        result=result if isinstance(result, dict) else None,
                        error=error if isinstance(error, dict) else None,
                    )
                )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._fail_pending(exc)

    async def _stop_dispatch(self) -> None:
        task = self._dispatch_task
        self._dispatch_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        self._fail_pending(ConnectionError("driver closed"))

    def _fail_pending(self, exc: BaseException) -> None:
        pending = list(self._pending.items())
        self._pending.clear()
        for _, future in pending:
            if not future.done():
                future.set_exception(exc)


def _supported_versions(data: object) -> list[str] | None:
    if not isinstance(data, dict):
        return None
    supported = data.get("supported")
    if not isinstance(supported, list):
        return None
    return [str(item) for item in supported]
