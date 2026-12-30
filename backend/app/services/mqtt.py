# Central IoT para ESP32 e ESP8266: cliente MQTT
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

import paho.mqtt.client as mqtt

from app.config import settings
from app.database import SessionLocal
from app.services.iot import process_status, process_telemetry
from app.services.realtime import RealtimeManager
from app.services import telemetry_buffer


LOGGER = logging.getLogger("centraliot.mqtt")


class MQTTService:
    def __init__(self, realtime_manager: RealtimeManager) -> None:
        self.realtime_manager = realtime_manager
        self.loop: asyncio.AbstractEventLoop | None = None
        self.connected = False
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="central-iot-backend")
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

        if settings.mqtt_username:
            self.client.username_pw_set(settings.mqtt_username, settings.mqtt_password)

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.client.connect_async(settings.mqtt_host, settings.mqtt_port, settings.mqtt_keepalive)
        self.client.loop_start()

    def stop(self) -> None:
        try:
            self.client.disconnect()
        finally:
            self.client.loop_stop()

    def publish_command(self, topic: str, payload: dict) -> bool:
        if not self.connected:
            return False
        message = json.dumps(payload, ensure_ascii=True)
        result = self.client.publish(topic, payload=message, qos=1)
        return result.rc == mqtt.MQTT_ERR_SUCCESS

    def _on_connect(self, client: mqtt.Client, userdata, flags, reason_code, properties) -> None:
        self.connected = reason_code == 0
        if not self.connected:
            LOGGER.error("Falha ao conectar no MQTT: %s", reason_code)
            return

        prefix = settings.mqtt_topic_prefix
        client.subscribe(f"{prefix}/+/telemetry", qos=1)
        client.subscribe(f"{prefix}/+/status", qos=1)
        LOGGER.info("Conectado ao MQTT e inscrito em %s/+/telemetry e %s/+/status", prefix, prefix)

    def _on_disconnect(self, client: mqtt.Client, userdata, disconnect_flags, reason_code, properties) -> None:
        self.connected = False
        LOGGER.warning("MQTT desconectado: %s", reason_code)

    def _on_message(self, client: mqtt.Client, userdata, msg: mqtt.MQTTMessage) -> None:
        # try/except cobre TODO o corpo — exceções nunca são engolidas silenciosamente pelo Paho
        try:
            try:
                payload = json.loads(msg.payload.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                LOGGER.warning("Payload MQTT invalido em %s", msg.topic)
                return

            if not isinstance(payload, dict):
                LOGGER.warning("Payload MQTT nao e dict em %s", msg.topic)
                return

            received_at = datetime.now(timezone.utc)
            snapshot = None

            with SessionLocal() as db:
                if msg.topic.endswith("/telemetry"):
                    snapshot = process_telemetry(db, msg.topic, payload)
                    if snapshot:
                        telemetry_buffer.push(
                            device_id=snapshot["id"],
                            payload=payload,
                            recorded_at=received_at,
                        )
                elif msg.topic.endswith("/status"):
                    snapshot = process_status(db, msg.topic, payload)

            if snapshot and self.loop:
                asyncio.run_coroutine_threadsafe(
                    self.realtime_manager.broadcast({"type": "device_update", "device": snapshot}),
                    self.loop,
                )

        except Exception:
            LOGGER.exception("Erro critico no _on_message para topico %s", msg.topic)
