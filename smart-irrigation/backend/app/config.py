import os
import secrets
from dataclasses import dataclass, field

DEV_SECRET = "dev-insecure-secret-change-me"


def _env_secret() -> str:
    # Without SECRET_KEY, a random one is used: tokens then stop working at each restart.
    return os.getenv("SECRET_KEY") or secrets.token_urlsafe(32)


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "sqlite:///./irrigation.db")
    mqtt_host: str = os.getenv("MQTT_HOST", "")
    mqtt_port: int = int(os.getenv("MQTT_PORT", "1883"))
    mqtt_username: str = os.getenv("MQTT_USERNAME", "")
    mqtt_password: str = os.getenv("MQTT_PASSWORD", "")
    mqtt_prefix: str = os.getenv("MQTT_PREFIX", "oepp")
    # Service token for integrations: "Authorization: Bearer <token>" gives full access. Leave empty to disable.
    api_token: str = os.getenv("API_TOKEN", "")
    # Signs user session tokens. Must be set (and kept secret) in production.
    secret_key: str = field(default_factory=_env_secret)
    token_ttl_hours: int = int(os.getenv("TOKEN_TTL_HOURS", str(24 * 7)))
    cors_origins: tuple[str, ...] = tuple(
        o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()
    )
    # Interval of the worker loop that computes recommendations and runs auto mode.
    engine_interval_s: int = int(os.getenv("ENGINE_INTERVAL_S", "300"))
    # Outside weather (ET0 fallback and 3-day forecast): open-meteo | none
    weather_provider: str = os.getenv("WEATHER_PROVIDER", "open-meteo")
    # Public URL of the dashboard, used in links inside SMS / WhatsApp messages.
    public_url: str = os.getenv("PUBLIC_URL", "http://localhost:8090")

    # ---- notifications: console (log only) | twilio | whatsapp_cloud --------
    sms_provider: str = os.getenv("SMS_PROVIDER", "console")
    whatsapp_provider: str = os.getenv("WHATSAPP_PROVIDER", "console")
    twilio_account_sid: str = os.getenv("TWILIO_ACCOUNT_SID", "")
    twilio_auth_token: str = os.getenv("TWILIO_AUTH_TOKEN", "")
    twilio_from: str = os.getenv("TWILIO_FROM", "")  # sender number or messaging service id (MG…)
    twilio_whatsapp_from: str = os.getenv("TWILIO_WHATSAPP_FROM", "")  # e.g. +14155238886
    whatsapp_cloud_token: str = os.getenv("WHATSAPP_CLOUD_TOKEN", "")
    whatsapp_phone_number_id: str = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
    # At most this many messages per user and hour (alerts storms must not flood a phone).
    notify_max_per_hour: int = int(os.getenv("NOTIFY_MAX_PER_HOUR", "6"))

    @property
    def weather_enabled(self) -> bool:
        return self.weather_provider not in ("", "none")


settings = Settings()
