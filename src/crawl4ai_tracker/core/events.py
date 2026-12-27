"""WebSocket event hub for real-time scan progress and system notifications."""

from __future__ import annotations

import json
from typing import Any

from fastapi import WebSocket


class EventBus:
    """Manages active WebSocket subscribers and broadcasts structured JSON events."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    @property
    def active_connections(self) -> int:
        return len(self._connections)

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        if not self._connections:
            return
        message = json.dumps({"type": event_type, **payload}, ensure_ascii=False, default=str)
        dead: list[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_text(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)
