# Central IoT para ESP32 e ESP8266: rotas dos dispositivos
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from __future__ import annotations

import asyncio

from sqlalchemy import select
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Device
from app.schemas import CommandPublishResponse, CommandRequest, DeviceDetail, DeviceSnapshot, DeviceWrite, TelemetryPoint
from app.services.iot import (
    build_command_payload,
    command_templates_for_device,
    create_device,
    delete_device,
    get_device,
    get_history,
    list_devices,
    metric_keys_from_device,
    serialize_device,
    update_device,
)


router = APIRouter(prefix='/api/v1', tags=['iot'])


def _device_or_404(device: Device | None) -> Device:
    if device is None:
        raise HTTPException(status_code=404, detail={'code': 'device_not_found', 'message': 'Device nao encontrado.'})
    return device


def _ensure_unique_identifier(db: Session, unique_identifier: str, current_id: int | None = None) -> None:
    existing = db.scalar(select(Device).where(Device.unique_identifier == unique_identifier))
    if existing and existing.id != current_id:
        raise HTTPException(status_code=409, detail={'code': 'duplicate_device', 'message': 'Ja existe um device com este identificador.'})


@router.get('/devices', response_model=list[DeviceSnapshot])
def read_devices(db: Session = Depends(get_db)) -> list[DeviceSnapshot]:
    return [DeviceSnapshot.model_validate(serialize_device(device)) for device in list_devices(db)]


@router.post('/devices', response_model=DeviceSnapshot, status_code=201)
def create_device_endpoint(payload: DeviceWrite, db: Session = Depends(get_db)) -> DeviceSnapshot:
    # Um dispositivo excluído pode ser cadastrado de novo com o mesmo identificador
    deleted = db.scalar(
        select(Device).where(Device.unique_identifier == payload.unique_identifier, Device.is_deleted.is_(True))
    )
    if deleted:
        deleted.is_deleted = False
        device = update_device(deleted, payload.model_dump(), db)
        return DeviceSnapshot.model_validate(serialize_device(device))

    _ensure_unique_identifier(db, payload.unique_identifier)
    device = create_device(db, payload.model_dump())
    return DeviceSnapshot.model_validate(serialize_device(device))


@router.get('/devices/{device_id}', response_model=DeviceDetail)
def read_device(
    device_id: int,
    history_limit: int = Query(default=360, ge=30, le=2000),
    db: Session = Depends(get_db),
) -> DeviceDetail:
    device = _device_or_404(get_device(db, device_id))
    history = [TelemetryPoint.model_validate(item) for item in get_history(db, device_id, history_limit)]
    commands = command_templates_for_device(device)
    metric_keys = metric_keys_from_device(device, history)
    return DeviceDetail(
        **serialize_device(device),
        history=history,
        commands=commands,
        metric_keys=metric_keys,
    )


@router.put('/devices/{device_id}', response_model=DeviceSnapshot)
def update_device_endpoint(device_id: int, payload: DeviceWrite, db: Session = Depends(get_db)) -> DeviceSnapshot:
    device = _device_or_404(get_device(db, device_id))
    _ensure_unique_identifier(db, payload.unique_identifier, current_id=device_id)
    device = update_device(device, payload.model_dump(), db)
    return DeviceSnapshot.model_validate(serialize_device(device))


@router.delete('/devices/{device_id}', status_code=204)
def delete_device_endpoint(device_id: int, db: Session = Depends(get_db)) -> Response:
    device = _device_or_404(get_device(db, device_id))
    delete_device(db, device)
    return Response(status_code=204)


@router.get('/devices/{device_id}/history', response_model=list[TelemetryPoint])
def read_device_history(
    device_id: int,
    limit: int = Query(default=360, ge=30, le=2000),
    db: Session = Depends(get_db),
) -> list[TelemetryPoint]:
    _device_or_404(get_device(db, device_id))
    return [TelemetryPoint.model_validate(item) for item in get_history(db, device_id, limit)]


@router.post('/devices/{device_id}/commands', response_model=CommandPublishResponse, status_code=202)
def publish_device_command(
    device_id: int,
    command: CommandRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> CommandPublishResponse:
    device = _device_or_404(get_device(db, device_id))
    current_status = device.state.last_status if device.state else None
    payload = build_command_payload(command.command_key, command.action, command.value, current_status)
    mqtt_service = request.app.state.mqtt

    if not mqtt_service.connected:
        raise HTTPException(status_code=503, detail={'code': 'mqtt_unavailable', 'message': 'Broker MQTT indisponivel.'})

    published = mqtt_service.publish_command(device.command_topic, payload)
    if not published:
        raise HTTPException(status_code=502, detail={'code': 'mqtt_publish_failed', 'message': 'Falha ao publicar comando MQTT.'})

    asyncio.run_coroutine_threadsafe(request.app.state.realtime.broadcast(
        {
            'type': 'command_published',
            'device_id': device.id,
            'topic': device.command_topic,
            'payload': payload,
        }
    ), mqtt_service.loop)
    return CommandPublishResponse(device_id=device.id, topic=device.command_topic, payload=payload, published=True)
