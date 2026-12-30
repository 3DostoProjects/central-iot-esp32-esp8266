# Central IoT para ESP32 e ESP8266: gravação da telemetria em lote
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
"""Buffer de telemetria thread-safe.

A thread do paho-mqtt grava via push() sem nenhum I/O.
O flush_worker (co-rotina asyncio) persiste em batch no PostgreSQL
a cada FLUSH_INTERVAL segundos usando run_in_executor.
"""
from __future__ import annotations

import asyncio
import logging
import threading
from datetime import datetime
from typing import Any

LOGGER = logging.getLogger("centraliot.telemetry_buffer")

_BUFFER_MAX     = 5_000   # máximo de registros em memória
_FLUSH_INTERVAL = 5.0     # segundos entre flushes
_FLUSH_BATCH    = 500     # registros por commit

_lock: threading.Lock = threading.Lock()
_buffer: list[dict[str, Any]] = []


def push(device_id: int, payload: dict[str, Any], recorded_at: datetime) -> None:
    """Chamada pela thread paho. Retorno imediato, sem I/O."""
    with _lock:
        if len(_buffer) >= _BUFFER_MAX:
            LOGGER.error(
                "Buffer cheio (%d registros). Descartando telemetria de device_id=%s.",
                _BUFFER_MAX, device_id,
            )
            return
        _buffer.append({"device_id": device_id, "payload": payload, "recorded_at": recorded_at})


def _flush_sync() -> int:
    """Executa commit em batch. Chamado via run_in_executor — não bloqueia o Event Loop."""
    with _lock:
        if not _buffer:
            return 0
        batch = _buffer[:_FLUSH_BATCH]
        del _buffer[:_FLUSH_BATCH]

    from app.database import SessionLocal
    from app.models import TelemetryEntry, DeviceState, Device
    from sqlalchemy import update

    try:
        with SessionLocal() as db:
            db.add_all([
                TelemetryEntry(
                    device_id=r["device_id"],
                    recorded_at=r["recorded_at"],
                    payload=r["payload"],
                )
                for r in batch
            ])
            
            # Atualiza o Device e DeviceState agregados em Batch rápido
            latest = {r["device_id"]: r for r in batch}
            for dev_id, r in latest.items():
                db.execute(
                    update(DeviceState)
                    .where(DeviceState.device_id == dev_id)
                    .values(last_payload=r["payload"], last_contact=r["recorded_at"], is_online=True)
                )
                db.execute(
                    update(Device)
                    .where(Device.id == dev_id)
                    .values(last_contact=r["recorded_at"], is_online=True)
                )
                
            db.commit()
        LOGGER.debug("Telemetria: %d registros inseridos e estados atualizados em batch.", len(batch))
        return len(batch)
    except Exception:
        LOGGER.exception("Erro no flush — recolocando %d registros no buffer.", len(batch))
        with _lock:
            for r in reversed(batch):
                if len(_buffer) < _BUFFER_MAX:
                    _buffer.insert(0, r)
        return 0


async def flush_worker() -> None:
    """Co-rotina assíncrona — registrar via asyncio.create_task() no lifespan."""
    LOGGER.info(
        "Telemetry flush worker iniciado (intervalo=%.1fs, batch=%d).",
        _FLUSH_INTERVAL, _FLUSH_BATCH,
    )
    loop = asyncio.get_running_loop()
    while True:
        await asyncio.sleep(_FLUSH_INTERVAL)
        await loop.run_in_executor(None, _flush_sync)
