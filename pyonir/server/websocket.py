from __future__ import annotations

import asyncio
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum, StrEnum
from typing import Any, TypeAlias

from pyonir import Pyonir

from .exceptions import PyonirException


class WebSocketException(PyonirException):
    """Base exception for WebSocket errors."""

class WebSocketDisconnect(WebSocketException):
    """Raised when a WebSocket connection is disconnected."""

    def __init__(self, code: int = 1000, reason: str = ""):
        self.code = code
        self.reason = reason

        super().__init__(
            f"WebSocket disconnected: {code}"
            + (f" ({reason})" if reason else "")
        )


class WebSocketStateError(WebSocketException):
    """Raised when an operation violates the WebSocket state."""


class WebSocketState(str, Enum):
    CONNECTING = "connecting"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"


class WebSocketMessageModes(StrEnum):
    JSON = 'json'
    TEXT = 'text'

class WebSocketGroup(StrEnum):
    GENERAL = "general"

class WebSocketEvent(StrEnum):
    """Standard WebSocket protocol events."""

    # Server → client
    CONNECTED = "connected"
    USER_JOINED = "user_joined"
    USER_LEFT = "user_left"
    MESSAGE = "message"
    ERROR = "error"

    # Client → server
    JOIN = "join"
    LEAVE = "leave"
    PING = "ping"
    PONG = "pong"

ClientId: TypeAlias = str

@dataclass(slots=True)
class WebSocketMessage:
    event: WebSocketEvent
    message: str | None = None
    client_id: str | None = None
    group: str | None = None
    timestamp: datetime | None = None
    data: dict[str, Any] | None = field(default_factory=dict)
    mode: WebSocketMessageModes = WebSocketMessageModes.JSON
    exclude_clients: list[ClientId] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.timestamp is None:
            self.timestamp = datetime.now(UTC)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event": self.event.value,
            "message": self.message,
            "client_id": self.client_id,
            "group": self.group,
            "timestamp": (
                self.timestamp.isoformat()
                if self.timestamp is not None
                else None
            ),
            "data": self.data,
        }

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(),
            separators=(",", ":"),
        )

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> WebSocketMessage:
        timestamp = payload.get("timestamp")

        if isinstance(timestamp, str):
            timestamp = datetime.fromisoformat(timestamp)

        return cls(
            event=WebSocketEvent(payload["event"]),
            message=payload.get("message"),
            client_id=payload.get("client_id"),
            group=payload.get("group"),
            timestamp=timestamp,
            data=payload.get("data", {}),
        )

    @classmethod
    def from_json(cls, payload: str | bytes) -> WebSocketMessage:
        return cls.from_dict(json.loads(payload))

    @classmethod
    def error(cls, client: PyonirWebSocketClient, msg: str | None = None):
        return cls(
            event=WebSocketEvent.ERROR,
            message= msg or "Websocket error occurred",
            client_id=client.client_id,
            group=client.group,
        )

    @classmethod
    def connected(cls, client: PyonirWebSocketClient):
        return cls(
            event=WebSocketEvent.CONNECTED,
            message=f"{client.client_id} has joined {client.group}",
            client_id=client.client_id,
            group=client.group,
            data={}
        )


@dataclass
class PyonirWebSocketClient:
    app: Pyonir
    _scope: dict[str, Any]
    _receive: Callable
    _send: Callable
    group: WebSocketGroup | None = None
    client_id: ClientId | None = None

    _state: WebSocketState = field(
        default=WebSocketState.CONNECTING,
        init=False,
        repr=False,
    )

    _send_lock: asyncio.Lock = field(
        default_factory=asyncio.Lock,
        init=False,
        repr=False,
    )

    # ---------------------------------------------------------
    # Properties
    # ---------------------------------------------------------

    @property
    def state(self) -> WebSocketState:
        return self._state

    @property
    def accepted(self) -> bool:
        return self._state == WebSocketState.CONNECTED

    @property
    def closed(self) -> bool:
        return self._state == WebSocketState.DISCONNECTED

    @property
    def manager(self) -> PyonirWebSocketManager:
        manager = getattr(self.app, "websocket_manager", None)

        if manager is None:
            raise RuntimeError(
                "WebSocket manager is not configured."
            )

        return manager

    @property
    def scope(self) -> dict[str, Any]:
        return self._scope

    @property
    def headers(self) -> list[tuple[bytes, bytes]]:
        return self._scope.get("headers", [])

    @property
    def client(self) -> tuple[str, int] | None:
        return self._scope.get("client")

    @property
    def path(self) -> str:
        return self._scope.get("path", "")

    @property
    def path_params(self) -> dict[str, Any]:
        return self._scope.get("path_params", {})

    @property
    def subprotocols(self) -> list[str]:
        return self._scope.get("subprotocols", [])

    # ---------------------------------------------------------
    # Connection management
    # ---------------------------------------------------------

    async def accept(
        self,
        subprotocol: str | None = None,
        headers: list[tuple[bytes, bytes]] | None = None,
    ) -> None:
        async with self._send_lock:
            self._ensure_state(WebSocketState.CONNECTING)

            if (
                subprotocol is not None
                and subprotocol not in self.subprotocols
            ):
                raise ValueError(
                    f"Unsupported WebSocket subprotocol: {subprotocol}"
                )

            message: dict[str, Any] = {
                "type": "websocket.accept",
            }

            if subprotocol is not None:
                message["subprotocol"] = subprotocol

            if headers:
                message["headers"] = headers

            try:
                await self._send(message)
            except OSError as exc:
                self._state = WebSocketState.DISCONNECTED
                raise WebSocketException(
                    "Failed to accept WebSocket connection."
                ) from exc
            except RuntimeError as exc:
                self._state = WebSocketState.DISCONNECTED
                raise WebSocketException(
                    "WebSocket transport failed during acceptance."
                ) from exc

            self._state = WebSocketState.CONNECTED

    async def close(
        self,
        code: int = 1000,
        reason: str = "",
    ) -> None:
        self._validate_close_code(code)

        async with self._send_lock:
            if self._state == WebSocketState.DISCONNECTED:
                return

            if self._state == WebSocketState.CONNECTING:
                message = {
                    "type": "websocket.close",
                    "code": code,
                    "reason": reason,
                }
            else:
                message = {
                    "type": "websocket.close",
                    "code": code,
                    "reason": reason,
                }

            try:
                await self._send(message)
            except (OSError, RuntimeError) as exc:
                raise WebSocketException(
                    "Failed to close WebSocket connection."
                ) from exc
            finally:
                self._state = WebSocketState.DISCONNECTED

    # ---------------------------------------------------------
    # Receiving messages
    # ---------------------------------------------------------

    async def receive(self) -> str | bytes:
        self._ensure_state(WebSocketState.CONNECTED)

        try:
            message = await self._receive()
        except (OSError, RuntimeError) as exc:
            self._state = WebSocketState.DISCONNECTED
            raise WebSocketException(
                "Failed to receive WebSocket message."
            ) from exc

        message_type = message.get("type")

        if message_type == "websocket.disconnect":
            self._state = WebSocketState.DISCONNECTED

            raise WebSocketDisconnect(
                code=message.get("code", 1005),
                reason=message.get("reason", ""),
            )

        if message_type != "websocket.receive":
            raise WebSocketStateError(
                f"Unexpected ASGI message type: {message_type!r}"
            )

        text = message.get("text")
        data = message.get("bytes")

        if text is not None and data is None:
            return text

        if data is not None and text is None:
            return data

        raise WebSocketStateError(
            "Invalid WebSocket message: expected either text or bytes."
        )

    async def receive_text(self) -> str:
        message = await self.receive()

        if not isinstance(message, str):
            raise WebSocketStateError(
                "Expected a text WebSocket message."
            )

        return message

    async def receive_bytes(self) -> bytes:
        message = await self.receive()

        if not isinstance(message, bytes):
            raise WebSocketStateError(
                "Expected a binary WebSocket message."
            )

        return message

    async def receive_json(
        self,
        mode: str = "text",
    ) -> Any:
        if mode == "text":
            data = await self.receive_text()
            return json.loads(data)

        if mode == "binary":
            data = await self.receive_bytes()
            return json.loads(data)

        raise ValueError(
            "mode must be either 'text' or 'binary'."
        )

    # ---------------------------------------------------------
    # Sending messages
    # ---------------------------------------------------------

    async def send(self, msg: WebSocketMessage) -> bool:
        try:
            if msg.mode == WebSocketMessageModes.JSON:
                msg.data['room_size'] = len(self.manager.clients)
                await self.send_json(msg.to_dict())
            elif msg.mode == WebSocketMessageModes.TEXT:
                await self.send_text(msg.message)
            return True
        except Exception:
            return False

    async def send_text(self, data: str) -> None:
        if not isinstance(data, str):
            raise TypeError("WebSocket text data must be a string.")

        await self._send_message({"text": data})

    async def send_bytes(self, data: bytes) -> None:
        if not isinstance(data, bytes):
            raise TypeError("WebSocket binary data must be bytes.")

        await self._send_message({"bytes": data})

    async def send_json(
        self,
        data: Any,
        mode: str = "text",
    ) -> None:
        encoded = json.dumps(data, separators=(",", ":"))

        if mode == "text":
            await self.send_text(encoded)
        elif mode == "binary":
            await self.send_bytes(encoded.encode("utf-8"))
        else:
            raise ValueError(
                "mode must be either 'text' or 'binary'."
            )

    async def _send_message(
        self,
        message: dict[str, Any],
    ) -> None:
        async with self._send_lock:
            self._ensure_state(WebSocketState.CONNECTED)

            try:
                await self._send({
                    "type": "websocket.send",
                    **message,
                })
            except (OSError, RuntimeError) as exc:
                self._state = WebSocketState.DISCONNECTED
                raise WebSocketException(
                    "Failed to send WebSocket message."
                ) from exc

    # ---------------------------------------------------------
    # Internal helpers
    # ---------------------------------------------------------

    def _ensure_state(self, expected: WebSocketState) -> None:
        if self._state != expected:
            raise WebSocketStateError(
                f"Expected WebSocket state {expected.value!r}, "
                f"got {self._state.value!r}."
            )

    @staticmethod
    def _validate_close_code(code: int) -> None:
        if not isinstance(code, int) or isinstance(code, bool):
            raise TypeError("WebSocket close code must be an integer.")

        if not (1000 <= code <= 4999):
            raise ValueError("Invalid WebSocket close code.")

        if code in {1004, 1005, 1006, 1015}:
            raise ValueError(
                f"WebSocket close code {code} is reserved."
            )


@dataclass
class PyonirWebSocketManager:

    clients: dict[ClientId, PyonirWebSocketClient] = field(default_factory=dict)

    _lock: asyncio.Lock = field(
        default_factory=asyncio.Lock,
        init=False,
        repr=False,
        compare=False,
    )

    async def connect(self, websocket_client: PyonirWebSocketClient) -> str:
        """
        Register an accepted WebSocket connection.

        The WebSocket must be accepted before registration.
        """

        if websocket_client.state != WebSocketState.CONNECTED:
            raise WebSocketStateError(
                "WebSocket must be accepted before registration."
            )

        if websocket_client.client_id is not None:
            raise WebSocketStateError(
                "WebSocket is already registered."
            )

        async with self._lock:
            # Recheck while holding the manager lock.
            if websocket_client.client_id is not None:
                raise WebSocketStateError(
                    "WebSocket is already registered."
                )

            client_id = self._generate_client_id(websocket_client)
            client_room = WebSocketGroup(websocket_client.path_params.get("room", "general"))
            websocket_client.group = client_room
            websocket_client.client_id = client_id
            self.clients[client_id] = websocket_client

        return client_id

    async def disconnect(self, websocket: PyonirWebSocketClient) -> bool:
        """
        Remove a client and all group memberships.

        Passing websocket protects against a stale connection
        accidentally removing a newer connection with the same ID.
        """
        client_id = websocket.client_id

        async with self._lock:
            current = self.clients.get(client_id)

            if current is None:
                return False

            if websocket is not None and current is not websocket:
                return False

            self.clients.pop(client_id, None)
            current._client_id = None
            current.group = None

        return True

    async def broadcast(self, websocket: PyonirWebSocketClient, message: WebSocketMessage) -> None:
        host_client_id = websocket.client_id
        async with self._lock:
            message.data['room_size'] = len(self.clients)
            for client_id, client_socket in self.clients.items():
               await client_socket.send(message)

    async def set_client(self, websocket: PyonirWebSocketClient, client_id: ClientId) -> None:
        async with self._lock:
            self.clients[client_id] = websocket

    async def get_client(self, client_id: ClientId) -> PyonirWebSocketClient | None:
        async with self._lock:
            return self.clients.get(client_id)

    async def get_clients(self) -> list[ClientId]:
        async with self._lock:
            return list(self.clients.keys())

    async def count(self) -> int:
        async with self._lock:
            return len(self.clients)

    async def join_group(self, websocket_client: PyonirWebSocketClient, group: WebSocketGroup) -> bool:

        async with self._lock:
            client: PyonirWebSocketClient = self.clients.get(websocket_client.client_id)
            if client:
                client.group = group

        return True

    @staticmethod
    def _generate_client_id(websocket_client: PyonirWebSocketClient) -> str:
        ua = [v.decode() for k, v in websocket_client.headers if k == b'user-agent'].pop().lower()

        if "edg/" in ua:
            ua = "edge"
        elif "chrome/" in ua and "edg/" not in ua:
            ua = "chrome"
        elif "firefox/" in ua:
            ua = "firefox"
        elif "safari/" in ua and "chrome/" not in ua:
            ua = "safari"
        else:
            us = "unknown"

        return f"{ua}_{secrets.token_urlsafe(8)}"

