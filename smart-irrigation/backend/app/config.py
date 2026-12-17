import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./irrigation.db")
    mqtt_host: str = os.getenv("MQTT_HOST", "")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    mqtt_username: str = os.getenv("MQTT_USERNAME", "")
    mqtt_password: str = os.getenv("MQTT_PASSWORD", "")
    mqtt_prefix: str = os.getenv("MQTT_PREFIX", "oepp")
    # When set, every write request must carry "Authorization: Bearer <token>".
    api_token: str = os.getenv("API_TOKEN", "")
    cors_origins: tuple[str, ...] = tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
    )
    # Interval of the worker loop that computes recommendations and runs auto mode.
    engine_interval_s: int = int(os.getenv("ENGINE_INTERVAL_S", "300"))


settings = Settings()
