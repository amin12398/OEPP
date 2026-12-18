"""Background worker: MQTT ingestion + periodic intelligence cycle.

Run with ``python -m app.worker``. MQTT callbacks only enqueue messages; all
database work happens on the main thread.
"""

from __future__ import annotations

import logging
import queue
import signal
import time

from .config import settings
from .db import SessionLocal, init_db
from .mqtt import StateMessage, StatusMessage, TelemetryMessage, connect_publisher, parse_message
from .services import automation, devices, engine, ingest, notifications, weather

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("worker")

inbox: queue.Queue = queue.Queue(maxsize=100_000)
running = True


def _on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        log.error("MQTT connection failed: %s", reason_code)
        return
    p = settings.mqtt_prefix
    client.subscribe([(f"{p}/+/telemetry", 1), (f"{p}/+/actuator/+/state", 1), (f"{p}/+/status", 1)])
    log.info("MQTT connected, subscribed to %s/+/telemetry, status and actuator states", p)


def _on_message(client, userdata, msg):
    parsed = parse_message(msg.topic, msg.payload)
    if parsed is not None:
        try:
            inbox.put_nowait(parsed)
        except queue.Full:
            log.error("inbox full, dropping message on %s", msg.topic)


def drain_inbox(max_items: int = 2000) -> int:
    batch = []
    while len(batch) < max_items:
        try:
            batch.append(inbox.get_nowait())
        except queue.Empty:
            break
    if not batch:
        return 0
    with SessionLocal() as session:
        # Telemetry is ingested per device so rejections are logged against its farm.
        by_device: dict[str, list] = {}
        for m in batch:
            if isinstance(m, TelemetryMessage):
                by_device.setdefault(m.device_id, []).extend(m.readings)
        for device_id, readings in by_device.items():
            if readings:
                res = ingest.ingest(session, readings, farm_id=devices.farm_of_device_id(session, device_id),
                                    device_id=device_id)
                if res.rejected:
                    log.warning("%s: %d readings rejected, e.g. %s", device_id, len(res.rejected), res.rejected[:3])
        for m in batch:
            if isinstance(m, StateMessage):
                automation.handle_actuator_state(session, m.actuator_key, m.payload)
            elif isinstance(m, StatusMessage):
                devices.heartbeat(session, m.device_id, m.payload)
        session.commit()
    return len(batch)


def send_notifications() -> None:
    with SessionLocal() as session:
        stats = notifications.dispatch_pending(session)
        session.commit()
    if any(stats.values()):
        log.info("notifications: %s", stats)


def refresh_weather() -> None:
    with SessionLocal() as session:
        stats = weather.refresh_all(session)
        session.commit()
    log.info("weather: %s", stats)


def run_engine_cycle() -> None:
    with SessionLocal() as session:
        stats = engine.run_cycle(session)
        session.commit()
    log.info("engine cycle: %s", stats)


def main() -> None:
    global running
    init_db()
    client = None
    if settings.mqtt_host:
        client = connect_publisher("oepp-worker", on_connect=_on_connect, on_message=_on_message)
    else:
        log.warning("MQTT_HOST not set: only the periodic engine runs (use HTTP ingestion)")

    def stop(*_):
        global running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    next_cycle = time.monotonic() + 10  # let telemetry arrive first
    next_notify = time.monotonic()
    next_weather = time.monotonic() + 5
    while running:
        try:
            drain_inbox()
            if time.monotonic() >= next_cycle:
                run_engine_cycle()
                next_cycle = time.monotonic() + settings.engine_interval_s
            if settings.weather_enabled and time.monotonic() >= next_weather:
                next_weather = time.monotonic() + 3600
                refresh_weather()
            if time.monotonic() >= next_notify:
                send_notifications()
                next_notify = time.monotonic() + 5
        except Exception:  # keep the worker alive; errors are logged with traceback
            log.exception("worker iteration failed")
            time.sleep(5)
        time.sleep(0.5)
    if client is not None:
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()
