# Central IoT para ESP32 e ESP8266: regras dos dispositivos, telemetria e comandos
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import Device, DeviceState, TelemetryEntry


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def build_topic(device_id: str, suffix: str) -> str:
    return f"{settings.mqtt_topic_prefix}/{device_id}/{suffix}"


def parse_topic(topic: str) -> tuple[str | None, str | None]:
    parts = topic.split('/')
    if len(parts) != 3 or parts[0] != settings.mqtt_topic_prefix:
        return None, None
    return parts[1], parts[2]


def device_title(unique_identifier: str) -> str:
    return unique_identifier.replace('-', ' ').replace('_', ' ').title()


BOOLEAN_COMMAND_IGNORED_KEYS = {'online', 'wifi_connected', 'device_id'}
NUMERIC_METRIC_IGNORED_KEYS = {'time_ms'}
LABELS = {
    'rssi': 'RSSI',
    'uptime': 'Uptime',
    'heap_free': 'Heap livre',
    'mpuTemp': 'Temperatura MPU',
    'potX': 'Joystick X',
    'potY': 'Joystick Y',
    'accX': 'Aceleração X',
    'accY': 'Aceleração Y',
    'accZ': 'Aceleração Z',
    'gyroX': 'Giro X',
    'gyroY': 'Giro Y',
    'gyroZ': 'Giro Z',
    'touch_raw': 'Touch bruto',
    'led_builtin': 'LED',
    'buzzer': 'Buzzer',
}


def label_for_key(key: str) -> str:
    return LABELS.get(key, key.replace('_', ' ').title())


def ensure_device(db: Session, unique_identifier: str) -> Device | None:
    device = db.scalar(
        select(Device)
        .options(selectinload(Device.state))
        .where(Device.unique_identifier == unique_identifier)
    )

    if device:
        if device.is_deleted:
            return None
        if device.state is None:
            device.state = DeviceState()
        return device

    device = Device(
        name=device_title(unique_identifier),
        description='Device registrado automaticamente via MQTT.',
        device_type='esp32',
        unique_identifier=unique_identifier,
        telemetry_topic=build_topic(unique_identifier, 'telemetry'),
        status_topic=build_topic(unique_identifier, 'status'),
        command_topic=build_topic(unique_identifier, 'cmd'),
        is_online=False,
    )
    device.state = DeviceState(is_online=False)
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def serialize_device(device: Device) -> dict[str, Any]:
    state = device.state
    last_contact = ensure_aware(device.last_contact)
    return {
        'id': device.id,
        'name': device.name,
        'description': device.description,
        'device_type': device.device_type,
        'unique_identifier': device.unique_identifier,
        'telemetry_topic': device.telemetry_topic,
        'status_topic': device.status_topic,
        'command_topic': device.command_topic,
        'is_online': bool(device.is_online),
        # isoformat() → str, não datetime → JSON serializable sem encoder customizado
        # Pydantic aceita ISO strings para campos datetime nos endpoints HTTP
        'last_contact': last_contact.isoformat() if last_contact else None,
        'last_payload': state.last_payload if state else None,
        'last_status': state.last_status if state else None,
    }


def refresh_online_flags(db: Session) -> None:
    threshold = utcnow() - timedelta(seconds=settings.device_offline_after_seconds)
    devices = db.scalars(
        select(Device)
        .options(selectinload(Device.state))
        .where(Device.is_deleted == False)
    ).all()
    dirty = False

    for device in devices:
        last_contact = ensure_aware(device.last_contact)
        is_stale = not last_contact or last_contact < threshold

        if is_stale and device.is_online:
            device.is_online = False
            dirty = True

        if is_stale and device.state and device.state.is_online:
            device.state.is_online = False
            dirty = True

    if dirty:
        db.commit()


def list_devices(db: Session) -> list[Device]:
    return db.scalars(
        select(Device)
        .options(selectinload(Device.state))
        .where(Device.is_deleted == False)
        .order_by(Device.is_online.desc(), Device.last_contact.desc(), Device.name.asc())
    ).all()


def get_device(db: Session, device_id: int) -> Device | None:
    return db.scalar(
        select(Device)
        .options(selectinload(Device.state))
        .where(Device.id == device_id)
        .where(Device.is_deleted == False)
    )


def get_history(db: Session, device_id: int, limit: int) -> list[TelemetryEntry]:
    safe_limit = max(30, min(limit, 2000))
    entries = db.scalars(
        select(TelemetryEntry)
        .where(TelemetryEntry.device_id == device_id)
        .order_by(TelemetryEntry.recorded_at.desc())
        .limit(safe_limit)
    ).all()
    return list(reversed(entries))


def build_command_payload(command_key: str, action: str, value: Any, current_status: dict[str, Any] | None) -> dict[str, Any]:
    if action == 'custom':
        if isinstance(value, dict):
            return value
        return {command_key: value}

    if action == 'toggle':
        current_value = None
        if current_status:
            current_value = current_status.get(command_key)
        if isinstance(current_value, bool):
            return {command_key: not current_value}
        return {command_key: True}

    return {command_key: action == 'on'}


def metric_keys_from_device(device: Device, history: list[TelemetryEntry] | None = None) -> list[str]:
    keys: set[str] = set()
    sources: list[dict[str, Any]] = []
    state = device.state
    if state and isinstance(state.last_payload, dict):
        sources.append(state.last_payload)
    if state and isinstance(state.last_status, dict):
        sources.append(state.last_status)
    if history:
        sources.extend(item.payload for item in history if isinstance(item.payload, dict))

    for payload in sources:
        for key, value in payload.items():
            if key in NUMERIC_METRIC_IGNORED_KEYS:
                continue
            if isinstance(value, bool):
                continue
            if isinstance(value, (int, float)):
                keys.add(key)

    priority = [
        'mpuTemp', 'rssi', 'potX', 'potY', 'accX', 'accY', 'accZ', 'gyroX', 'gyroY', 'gyroZ',
        'touch_raw', 'heap_free', 'uptime', 'temperature', 'humidity'
    ]
    ordered = [key for key in priority if key in keys]
    remainder = sorted(keys.difference(ordered))
    return ordered + remainder


def command_templates_for_device(device: Device) -> list[dict[str, Any]]:
    state_payload = device.state.last_status if device.state and isinstance(device.state.last_status, dict) else {}
    telemetry_payload = device.state.last_payload if device.state and isinstance(device.state.last_payload, dict) else {}
    commands: list[dict[str, Any]] = []
    added: set[tuple[str, str, Any]] = set()

    def add_button(name: str, key: str, action: str, preset_value: Any = None, command_type: str = 'boolean') -> None:
        signature = (key, action, str(preset_value))
        if signature in added:
            return
        added.add(signature)
        commands.append({
            'id': f'{key}:{action}:{preset_value}',
            'name': name,
            'command_key': key,
            'command_type': command_type,
            'supported_action': action,
            'preset_value': preset_value,
            'example_payload': {key: preset_value} if action == 'custom' else {key: action == 'on'},
        })

    if device.unique_identifier == 'dostolab_board_v2':
        add_button('Ligar LED', 'led_builtin', 'on')
        add_button('Desligar LED', 'led_builtin', 'off')
        add_button('Alternar LED', 'led_builtin', 'toggle')
        add_button('Ligar buzzer', 'buzzer', 'on')
        add_button('Desligar buzzer', 'buzzer', 'off')
        add_button('Alternar buzzer', 'buzzer', 'toggle')
        add_button('Beep curto', 'beep_ms', 'custom', 150, 'number')
        add_button('Beep médio', 'beep_ms', 'custom', 400, 'number')
        add_button('Beep longo', 'beep_ms', 'custom', 800, 'number')
        return commands

    SAFE_PREFIXES = ('relay', 'rgb_', 'led', 'buzzer', 'switch', 'pump', 'fan', 'valve')

    def is_safe_command_key(key: str) -> bool:
        if key in BOOLEAN_COMMAND_IGNORED_KEYS:
            return False
        for prefix in SAFE_PREFIXES:
            if key == prefix or key.startswith(prefix):
                return True
        return False

    for source in (state_payload, telemetry_payload):
        for key, value in source.items():
            if key in BOOLEAN_COMMAND_IGNORED_KEYS:
                continue
            if not is_safe_command_key(key):
                continue
            if isinstance(value, bool):
                add_button(f'Ligar {label_for_key(key)}', key, 'on')
                add_button(f'Desligar {label_for_key(key)}', key, 'off')
                add_button(f'Alternar {label_for_key(key)}', key, 'toggle')

    return commands


def create_device(db: Session, payload: dict[str, Any]) -> Device:
    device = Device(**payload, is_online=False)
    device.state = DeviceState(is_online=False)
    db.add(device)
    db.commit()
    db.refresh(device)
    return device


def update_device(device: Device, payload: dict[str, Any], db: Session) -> Device:
    for key, value in payload.items():
        setattr(device, key, value)
    db.commit()
    db.refresh(device)
    return device


def delete_device(db: Session, device: Device) -> None:
    device.is_deleted = True
    db.commit()


def process_telemetry(db: Session, topic: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    unique_identifier, topic_type = parse_topic(topic)
    if not unique_identifier or topic_type != 'telemetry':
        return None

    now = utcnow()
    device = ensure_device(db, unique_identifier)
    if not device:
        return None
    state = device.state

    # Snapshot construído em RAM pura — zero I/O na thread do Paho.
    # Usa o payload FRESCO da mensagem (não o stale do DB).
    # isoformat() para last_contact → JSON serializable sem encoder customizado.
    # O commit de is_online/last_payload/TelemetryEntry acontece via telemetry_buffer (a cada 5s).
    return {
        'id': device.id,
        'name': device.name,
        'description': device.description,
        'device_type': device.device_type,
        'unique_identifier': device.unique_identifier,
        'telemetry_topic': device.telemetry_topic,
        'status_topic': device.status_topic,
        'command_topic': device.command_topic,
        'is_online': True,
        'last_contact': now.isoformat(),
        'last_payload': payload,
        'last_status': state.last_status if state else None,
    }


def process_status(db: Session, topic: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    unique_identifier, topic_type = parse_topic(topic)
    if not unique_identifier or topic_type != 'status':
        return None

    now = utcnow()
    device = ensure_device(db, unique_identifier)
    if not device:
        return None
    is_online = bool(payload.get('online', True))
    device.is_online = is_online
    if is_online:
        device.last_contact = now
    device.state.is_online = is_online
    if is_online:
        device.state.last_contact = now
    device.state.last_status = payload

    db.commit()
    db.refresh(device)
    return serialize_device(device)


def prune_old_telemetry(db: Session) -> int:
    cutoff = utcnow() - timedelta(days=settings.telemetry_retention_days)
    result = db.execute(delete(TelemetryEntry).where(TelemetryEntry.recorded_at < cutoff))
    deleted_rows = result.rowcount or 0
    if deleted_rows:
        db.commit()
    return deleted_rows


def seed_defaults(db: Session) -> None:
    has_devices = db.scalar(select(Device.id).limit(1))
    if has_devices or not settings.seed_sample_data:
        db.commit()
        return

    now = utcnow()
    device = Device(
        name='ESP32 Lab',
        description='Device de exemplo para validacao local do dashboard.',
        device_type='sensor-relay',
        unique_identifier='esp32-lab',
        telemetry_topic=build_topic('esp32-lab', 'telemetry'),
        status_topic=build_topic('esp32-lab', 'status'),
        command_topic=build_topic('esp32-lab', 'cmd'),
        is_online=True,
        last_contact=now,
    )
    last_payload = None
    for offset in range(12):
        recorded_at = now - timedelta(minutes=(11 - offset) * 5)
        payload = {
            'temperature': round(24.6 + offset * 0.35, 1),
            'humidity': round(58.0 + offset * 0.45, 1),
            'rssi': -62 + offset,
            'uptime': 120000 + offset * 900,
        }
        last_payload = payload
        device.telemetry_entries.append(TelemetryEntry(recorded_at=recorded_at, payload=payload))

    device.state = DeviceState(
        last_payload=last_payload,
        last_status={'online': True, 'relay1': False},
        last_contact=now,
        is_online=True,
    )

    db.add(device)
    db.commit()
