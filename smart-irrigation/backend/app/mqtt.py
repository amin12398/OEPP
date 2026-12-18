"""MQTT client helpers and message parsing.

Topics (``{p}`` = MQTT_PREFIX, default ``oepp``)::

    {p}/{device_id}/telemetry                      device → platform
        {"ts": "2026-12-17T10:00:00Z",              (optional, defaults to reception time)
         "readings": {"gh1-z1-moist-a": 27.4, "gh1-air-t": 24.1}}
        or "readings": [{"sensor": "gh1-z1-moist-a", "value": 27.4, "ts": ...}, ...]

    {p}/{device_id}/status                         device → platform (heartbeat, every few minutes)
        {"fw": "1.2.0", "rssi": -67, "supply_v": 12.3, "uptime_s": 86400, "buffered": 0}
        (a broker last-will of {"online": false} marks the controller offline at once)

    {p}/{device_id}/actuator/{actuator_key}/state  device → platform
        {"state": "open" | "closed", "event_id": 42, "volume_l": 315.2}

    {p}/{device_id}/actuator/{actuator_key}/cmd    platform → device
        {"action": "open", "duration_s": 900, "event_id": 42, "command_id": 7}
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import paho.mqtt.client as mqtt

from .config import settings
from .services import automation
from .services.ingest import Reading, parse_time

log = logging.getLogger(__name__)


@dataclass
class TelemetryMessage:
    device_id: str
    readings: list[Reading]


@dataclass
class StatusMessage:
    device_id: str
    payload: dict


@dataclass
class StateMessage:
    device_id: str
    actuator_key: str
    payload: dict


def parse_message(topic: str, raw: bytes) -> TelemetryMessage | StateMessage | StatusMessage | None:
    parts = topic.split("/")
    if len(parts) < 3 or parts[0] != settings.mqtt_prefix:
        return None
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        log.warning("invalid JSON on %s", topic)
        return None
    if not isinstance(payload, dict):
        return None
    device_id = parts[1]
    if len(parts) == 3 and parts[2] == "telemetry":
        try:
            default_ts = parse_time(payload.get("ts"))
        except ValueError:
            default_ts = None
        items = payload.get("readings", [])
        readings: list[Reading] = []
        if isinstance(items, dict):
            readings = [Reading(k, v, default_ts) for k, v in items.items()]
        elif isinstance(items, list):
            for it in items:
                if isinstance(it, dict) and "sensor" in it and "value" in it:
                    try:
                        ts = parse_time(it.get("ts")) or default_ts
                    except ValueError:
                        ts = default_ts
                    readings.append(Reading(str(it["sensor"]), it["value"], ts))
        return TelemetryMessage(device_id, readings)
    if len(parts) == 3 and parts[2] == "status":
        return StatusMessage(device_id, payload)
    if len(parts) == 5 and parts[2] == "actuator" and parts[4] == "state":
        return StateMessage(device_id, parts[3], payload)
    return None


def make_client(client_id: str, persistent: bool) -> mqtt.Client:
    # A persistent session (fixed id, clean_session=False) lets the broker queue QoS 1 telemetry
    # while the worker restarts. Publish-only clients use a unique id and a clean session.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, clean_session=not persistent)
    if settings.mqtt_username:
        client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    return client


def connect_publisher(client_id: str, on_connect=None, on_message=None) -> mqtt.Client:
    client = make_client(client_id, persistent=on_message is not None)
    if on_connect:
        client.on_connect = on_connect
    if on_message:
        client.on_message = on_message
    client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
    client.loop_start()
    automation.set_publisher(automation.MqttPublisher(client))
    log.info("MQTT publisher %s → %s:%s", client_id, settings.mqtt_host, settings.mqtt_port)
    return client
