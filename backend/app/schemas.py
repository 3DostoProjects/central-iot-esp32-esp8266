# Central IoT para ESP32 e ESP8266: formatos da API
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DeviceSnapshot(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    device_type: str
    unique_identifier: str
    telemetry_topic: str
    status_topic: str
    command_topic: str
    is_online: bool
    last_contact: datetime | None = None
    last_payload: dict[str, Any] | None = None
    last_status: dict[str, Any] | None = None


class TelemetryPoint(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    recorded_at: datetime
    payload: dict[str, Any]


class CommandTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    command_key: str
    command_type: str
    supported_action: str
    preset_value: Any | None = None
    example_payload: dict[str, Any] | None = None


class DeviceDetail(DeviceSnapshot):
    history: list[TelemetryPoint] = Field(default_factory=list)
    commands: list[CommandTemplateOut] = Field(default_factory=list)
    metric_keys: list[str] = Field(default_factory=list)


class DeviceWrite(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default='')
    device_type: str = Field(default='generic', min_length=1, max_length=80)
    unique_identifier: str = Field(min_length=1, max_length=120)
    telemetry_topic: str = Field(min_length=1, max_length=255)
    status_topic: str = Field(min_length=1, max_length=255)
    command_topic: str = Field(min_length=1, max_length=255)


class CommandRequest(BaseModel):
    command_key: str = Field(default='relay1')
    action: Literal['on', 'off', 'toggle', 'custom'] = Field(default='toggle')
    value: Any = None


class CommandPublishResponse(BaseModel):
    device_id: int
    topic: str
    payload: dict[str, Any]
    published: bool


class HealthResponse(BaseModel):
    status: str
    service: str
    database: str
    mqtt: str
    timestamp: datetime
