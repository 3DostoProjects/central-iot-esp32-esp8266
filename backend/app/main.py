# Central IoT para ESP32 e ESP8266: API, WebSocket e tarefas de fundo
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from __future__ import annotations

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.routers.api import router as api_router
from app.schemas import HealthResponse
from app.services.iot import prune_old_telemetry, refresh_online_flags, seed_defaults
from app.services.mqtt import MQTTService
from app.services.realtime import RealtimeManager
from app.services.telemetry_buffer import flush_worker


logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
LOGGER = logging.getLogger("centraliot.app")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _startup_sync() -> None:
    """Operações síncronas de startup — executadas via run_in_executor para não bloquear o Event Loop."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        # Migração simples (idempotente) para soft-delete
        db.execute(text("ALTER TABLE devices ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN NOT NULL DEFAULT FALSE;"))
        db.commit()
        seed_defaults(db)
        refresh_online_flags(db)


def run_maintenance() -> None:
    with SessionLocal() as db:
        refresh_online_flags(db)
        prune_old_telemetry(db)


async def maintenance_loop(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        await asyncio.sleep(300)
        try:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, run_maintenance)
        except Exception:
            LOGGER.exception("Falha no loop de manutencao")


@asynccontextmanager
async def lifespan(app: FastAPI):
    loop = asyncio.get_running_loop()

    # Bloqueia em thread separada — Event Loop permanece livre
    await loop.run_in_executor(None, _startup_sync)

    app.state.realtime = RealtimeManager()
    app.state.stop_event = asyncio.Event()
    app.state.mqtt = MQTTService(app.state.realtime)
    app.state.mqtt.start(loop)
    app.state.maintenance_task = asyncio.create_task(
        maintenance_loop(app.state.stop_event), name="maintenance-loop"
    )
    app.state.flush_task = asyncio.create_task(
        flush_worker(), name="telemetry-flush"
    )

    try:
        yield
    finally:
        app.state.stop_event.set()
        app.state.mqtt.stop()
        for task in (app.state.maintenance_task, app.state.flush_task):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


app = FastAPI(title=settings.project_name, lifespan=lifespan)
app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.app_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
def healthcheck(request: Request) -> HealthResponse:
    database_status = "ok"
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
    except Exception:
        database_status = "error"

    mqtt_status = "connected" if request.app.state.mqtt.connected else "disconnected"
    status = "ok" if database_status == "ok" else "degraded"
    return HealthResponse(
        status=status,
        service="central-iot-backend",
        database=database_status,
        mqtt=mqtt_status,
        timestamp=utcnow(),
    )


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "Use /api/health ou abra o frontend via Nginx."}


@app.websocket("/ws/live")
async def websocket_live(websocket: WebSocket) -> None:
    manager = websocket.app.state.realtime
    await manager.connect(websocket)
    await websocket.send_json({"type": "hello", "message": "live stream connected"})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await manager.disconnect(websocket)
    except Exception:
        await manager.disconnect(websocket)
