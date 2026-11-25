from __future__ import annotations
import asyncio
import json
import uuid

from dataclasses import dataclass, field
from typing import Any, AsyncGenerator, Dict, Optional

from pyonir.services.service import AppCoT
from pyonir.services import PyonirService


@dataclass
class SSEClient:
    id: str
    queue: asyncio.Queue = field(
        default_factory=lambda: asyncio.Queue(maxsize=100)
    )
    connected: bool = True


class PyonirSSE(PyonirService):
    """
    Reusable Server-Sent Events service.

    Each instance manages its own clients and events.
    No dependency on Pyonir request or application classes.
    """

    def __init__(self, pyonir_app: AppCoT, retry: int = 1000, heartbeat: float = 15.0, max_queue_size: int = 100):
        super().__init__(pyonir_app)
        if retry < 0:
            raise ValueError("retry must be non-negative")
        if heartbeat <= 0:
            raise ValueError("heartbeat must be positive")
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be positive")

        self.retry = retry
        self.heartbeat = heartbeat
        self.max_queue_size = max_queue_size
        self._clients: Dict[str, SSEClient] = {}

    @property
    def clients(self) -> Dict[str, SSEClient]:
        return self._clients.copy()

    @property
    def client_count(self) -> int:
        return len(self._clients)

    @staticmethod
    def format_event(
        data: Any = None,
        event: Optional[str] = None,
        event_id: Optional[str] = None,
        retry: Optional[int] = None,
    ) -> str:
        """Format an SSE message according to the EventSource protocol."""

        lines = []

        if event is not None:
            if "\n" in event or "\r" in event:
                raise ValueError("Invalid SSE event name")
            lines.append(f"event: {event}")

        if event_id is not None:
            if "\n" in event_id or "\r" in event_id or "\x00" in event_id:
                raise ValueError("Invalid SSE event ID")
            lines.append(f"id: {event_id}")

        if retry is not None:
            if retry < 0:
                raise ValueError("retry must be non-negative")
            lines.append(f"retry: {retry}")

        if data is not None:
            payload = json.dumps(data, default=str, ensure_ascii=False)

            for line in payload.splitlines():
                lines.append(f"data: {line}")

        return "\n".join(lines) + "\n\n"

    def _register(self, client_id: Optional[str] = None) -> SSEClient:
        client_id = client_id or uuid.uuid4().hex

        # Each connection gets its own unique identifier.
        if client_id in self._clients:
            raise ValueError(f"Client already connected: {client_id}")

        client = SSEClient(
            id=client_id,
            queue=asyncio.Queue(maxsize=self.max_queue_size),
        )

        self._clients[client_id] = client
        return client

    def _enqueue(self, client: SSEClient, message: str) -> bool:
        if not client.connected:
            return False

        try:
            client.queue.put_nowait(message)
            return True
        except asyncio.QueueFull:
            # Disconnect slow clients instead of silently losing events.
            self.disconnect(client.id)
            return False

    def disconnect(self, client_id: str) -> bool:
        """Mark a connection for closure and unregister it."""

        client = self._clients.pop(client_id, None)

        if client is None:
            return False

        client.connected = False

        # Wake the streaming generator if it is waiting for an event.
        try:
            client.queue.put_nowait(None)
        except asyncio.QueueFull:
            try:
                client.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
            client.queue.put_nowait(None)

        return True

    def publish(
        self,
        event: str,
        data: Any,
        event_id: Optional[str] = None,
    ) -> int:
        """Broadcast an event to all connected clients."""

        message = self.format_event(
            event=event,
            data=data,
            event_id=event_id or uuid.uuid4().hex,
        )

        delivered = 0

        for client in list(self._clients.values()):
            if self._enqueue(client, message):
                delivered += 1

        return delivered

    def send(
        self,
        client_id: str,
        event: str,
        data: Any,
        event_id: Optional[str] = None,
    ) -> bool:
        """Send an event to a specific connection."""

        client = self._clients.get(client_id)

        if client is None:
            return False

        message = self.format_event(
            event=event,
            data=data,
            event_id=event_id or uuid.uuid4().hex,
        )

        return self._enqueue(client, message)

    async def stream(
        self,
        request=None,
        client_id: Optional[str] = None,
    ) -> AsyncGenerator[str, None]:
        """Create and manage a streaming SSE connection."""

        client = self._register(client_id)

        try:
            yield self.format_event(
                event="connected",
                data={"client_id": client.id},
                retry=self.retry,
            )

            while client.connected:
                try:
                    message = await asyncio.wait_for(
                        client.queue.get(),
                        timeout=self.heartbeat,
                    )

                    if message is None:
                        break

                    if not client.connected:
                        break

                    yield message

                except asyncio.TimeoutError:
                    # SSE comment: keeps proxies/connections alive.
                    yield ": heartbeat\n\n"

        finally:
            self.disconnect(client.id)


class PyonirSSEManager:

    def __init__(self):
        self._services = {}

    def register(self, name: str, service):
        self._services[name] = service
        return service

    def get(self, name: str):
        return self._services[name]

    async def startup(self):
        for service in self._services.values():
            if hasattr(service, "start"):
                await service.start()

    async def shutdown(self):
        for service in reversed(list(self._services.values())):
            if hasattr(service, "stop"):
                await service.stop()