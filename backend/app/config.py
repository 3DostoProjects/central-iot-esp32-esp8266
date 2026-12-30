# Central IoT para ESP32 e ESP8266: configuração (lê o .env)
# Dostoiewsky Carvalho | DostoLab Tecnologia LTDA | https://dostolab.com.br
# Licença: veja o arquivo LICENSE
import os

from pydantic import BaseModel, Field


def env_bool(name: str, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name: str, default: list[str]) -> list[str]:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return [item.strip() for item in raw_value.split(",") if item.strip()]


class Settings(BaseModel):
    project_name: str = Field(default_factory=lambda: os.getenv("PROJECT_NAME", "Central IoT"))
    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    app_host: str = Field(default_factory=lambda: os.getenv("APP_HOST", "0.0.0.0"))
    app_port: int = Field(default_factory=lambda: int(os.getenv("APP_PORT", "8000")))
    app_cors_origins: list[str] = Field(
        default_factory=lambda: env_list(
            "APP_CORS_ORIGINS",
            ["http://localhost:8088", "http://127.0.0.1:8088"],
        )
    )
    log_level: str = Field(default_factory=lambda: os.getenv("LOG_LEVEL", "INFO"))

    database_url: str = Field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL",
            "postgresql+psycopg://centraliot:change-me@postgres:5432/centraliot",
        )
    )

    mqtt_host: str = Field(default_factory=lambda: os.getenv("MQTT_HOST", "mosquitto"))
    mqtt_port: int = Field(default_factory=lambda: int(os.getenv("MQTT_PORT", "1883")))
    mqtt_username: str = Field(default_factory=lambda: os.getenv("MQTT_USERNAME", ""))
    mqtt_password: str = Field(default_factory=lambda: os.getenv("MQTT_PASSWORD", ""))
    mqtt_keepalive: int = Field(default_factory=lambda: int(os.getenv("MQTT_KEEPALIVE", "60")))
    mqtt_topic_prefix: str = Field(default_factory=lambda: os.getenv("MQTT_TOPIC_PREFIX", "dostolab"))

    telemetry_retention_days: int = Field(default_factory=lambda: int(os.getenv("TELEMETRY_RETENTION_DAYS", "1")))
    device_offline_after_seconds: int = Field(default_factory=lambda: int(os.getenv("DEVICE_OFFLINE_AFTER_SECONDS", "60")))
    seed_sample_data: bool = Field(default_factory=lambda: env_bool("SEED_SAMPLE_DATA", True))


settings = Settings()
