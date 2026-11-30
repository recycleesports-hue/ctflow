"""Диспетчер событий реального времени (WebSocket-соединения текущего процесса)."""
from fastapi import WebSocket


class EventHub:
    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = {}

    async def connect(self, user_id: int, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.setdefault(user_id, set()).add(ws)

    def disconnect(self, user_id: int, ws: WebSocket) -> None:
        sockets = self._connections.get(user_id)
        if sockets:
            sockets.discard(ws)
            if not sockets:
                del self._connections[user_id]

    def online_users(self) -> set[int]:
        return set(self._connections)

    async def publish(self, user_ids, event: dict) -> None:
        for uid in set(user_ids):
            for ws in list(self._connections.get(uid, ())):
                try:
                    await ws.send_json(event)
                except Exception:
                    self.disconnect(uid, ws)


hub = EventHub()
