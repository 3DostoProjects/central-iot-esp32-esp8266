# Central IoT para ESP32 e ESP8266: envio ao vivo pelo WebSocket
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
import asyncio

from fastapi import WebSocket


class RealtimeManager:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections.add(websocket)

    async def disconnect(self, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections.discard(websocket)

    async def broadcast(self, message: dict) -> None:
        async with self._lock:
            connections = list(self._connections)

        async def _send(connection):
            try:
                await connection.send_json(message)
            except Exception:
                async with self._lock:
                    self._connections.discard(connection)

        if connections:
            await asyncio.gather(*[_send(c) for c in connections])
