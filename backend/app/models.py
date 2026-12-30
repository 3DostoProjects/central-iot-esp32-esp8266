# Central IoT para ESP32 e ESP8266: tabelas
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Device(Base):
    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    description = Column(Text, nullable=False, default="")
    device_type = Column(String(80), nullable=False, default="generic")
    unique_identifier = Column(String(120), nullable=False, unique=True, index=True)
    telemetry_topic = Column(String(255), nullable=False)
    status_topic = Column(String(255), nullable=False)
    command_topic = Column(String(255), nullable=False)
    is_online = Column(Boolean, nullable=False, default=False)
    is_deleted = Column(Boolean, nullable=False, default=False, server_default='false')
    last_contact = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    telemetry_entries = relationship(
        "TelemetryEntry",
        back_populates="device",
        cascade="all, delete-orphan",
        order_by="TelemetryEntry.recorded_at.desc()",
    )
    state = relationship(
        "DeviceState",
        back_populates="device",
        uselist=False,
        cascade="all, delete-orphan",
    )


class DeviceState(Base):
    __tablename__ = "device_states"

    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True)
    last_payload = Column(JSON, nullable=True)
    last_status = Column(JSON, nullable=True)
    last_contact = Column(DateTime(timezone=True), nullable=True)
    is_online = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    device = relationship("Device", back_populates="state")


class TelemetryEntry(Base):
    __tablename__ = "telemetry_entries"

    id = Column(Integer, primary_key=True, index=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    recorded_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)
    payload = Column(JSON, nullable=False)

    device = relationship("Device", back_populates="telemetry_entries")


class CommandTemplate(Base):
    __tablename__ = "command_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), nullable=False)
    command_key = Column(String(80), nullable=False)
    command_type = Column(String(40), nullable=False, default="boolean")
    supported_action = Column(String(40), nullable=False)
    example_payload = Column(JSON, nullable=True)
