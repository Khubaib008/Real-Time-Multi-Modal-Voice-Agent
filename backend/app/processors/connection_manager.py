"""Connection manager for active WebSocket sessions."""

from __future__ import annotations

import asyncio
import time
import uuid
from typing import Optional

from starlette.websockets import WebSocket


class ConnectionManager:
    """Manages active WebSocket connections and session state."""

    def __init__(self) -> None:
        self.active_connections: dict[str, WebSocket] = {}
        self.session_states: dict[str, dict] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, session_id: str) -> None:
        async with self._lock:
            self.active_connections[session_id] = websocket
            self.session_states[session_id] = {"connected_at": time.time()}

    async def disconnect(self, session_id: str) -> None:
        async with self._lock:
            self.active_connections.pop(session_id, None)
            self.session_states.pop(session_id, None)

    async def send_json(self, session_id: str, message: dict) -> bool:
        ws = self.active_connections.get(session_id)
        if not ws:
            return False
        try:
            await ws.send_json(message)
            return True
        except Exception:
            await self.disconnect(session_id)
            return False

    async def send_bytes(self, session_id: str, data: bytes) -> bool:
        ws = self.active_connections.get(session_id)
        if not ws:
            return False
        try:
            await ws.send_bytes(data)
            return True
        except Exception:
            await self.disconnect(session_id)
            return False

    def get_connection(self, session_id: str) -> Optional[WebSocket]:
        return self.active_connections.get(session_id)

    def session_exists(self, session_id: str) -> bool:
        return session_id in self.active_connections

    def generate_session_id(self) -> str:
        return f"sess_{uuid.uuid4().hex[:12]}"
