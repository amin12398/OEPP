"""Greenhouse simulator: stands in for the ESP32 controllers of the demo farm.

It models greenhouse climate, root-zone moisture (drying by crop ET, wetting
by drip irrigation, drainage above field capacity), EC, line flow and
pressure, and it obeys valve commands exactly like the firmware does.

Transport:
  * MQTT (``--mqtt-host``): telemetry + actuator state published, commands subscribed;
  * HTTP (``--api``, default): readings POSTed to /api/ingest, commands polled.

Examples:
  python simulate.py --api http://localhost:8000 --backfill-hours 48
  python simulate.py --mqtt-host localhost --drying-factor 20 --fault leak:2
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

PREFIX = "oepp"
CLIMATE_DEVICE = "esp32-gh1-climate"

# Must match backend/app/seed.py
FC, WP = 30.0, 13.0  # field capacity / wilting point, vol %
ROOT_DEPTH_M = 0.4
AREA_M2 = 1000
WETTED = 0.6
EXPECTED_FLOW_LPM = 2200 * 2.0 / 60  # emitters × L/h
KC = {1: 1.15, 2: 0.95, 3: 0.6}  # crop stage differs per zone (planting dates)


@dataclass
class ZoneSim:
    n: int
    theta: float  # root-zone volumetric moisture, %
    deep: float = 0.0  # 30 cm sensor lags the 15 cm one
    ec: float = 1.9
    valve_open: bool = False
    close_at: datetime | None = None
    event_id: int | None = None
    volume_l: float = 0.0
    faults: set[str] = field(default_factory=set)

    @property
    def device(self) -> str:
        return f"esp32-gh1-z{self.n}"

    @property
    def valve_key(self) -> str:
        return f"gh1-z{self.n}-valve"


def air_temperature(t: datetime) -> float:
    h = (t.hour + t.minute / 60 + 1) % 24  # Morocco is UTC+1
    return 20 + 8 * math.sin((h - 8) / 24 * 2 * math.pi) + random.gauss(0, 0.3)


def air_humidity(temp: float) -> float:
    return max(35.0, min(98.0, 85 - 2.2 * (temp - 12) + random.gauss(0, 1.5)))


def hourly_et0_mm(t: datetime) -> float:
    """Indoor ET0 ≈ 1.9 mm/day in December, distributed over daylight hours."""
    h = (t.hour + t.minute / 60 + 1) % 24
    if not 7 <= h <= 18:
        return 0.01
    return 1.9 * (math.pi / 22) * math.sin((h - 7) / 11 * math.pi)


class Simulator:
    def __init__(self, args) -> None:
        self.args = args
        self.zones = {
            1: ZoneSim(1, theta=25.2),
            2: ZoneSim(2, theta=27.6),
            3: ZoneSim(3, theta=28.6),
        }
        for z in self.zones.values():
            z.deep = z.theta
        self.stuck: set[str] = set()
        for f in args.fault or []:
            kind, _, target = f.partition(":")
            if kind == "stuck":
                self.stuck.add(target)
            else:
                self.zones[int(target)].faults.add(kind)
        self.lock = threading.Lock()
        self.stuck_values: dict[str, float] = {}
        self.mqtt = None
        self.pending_states: list[tuple[ZoneSim, dict]] = []
        self.started = time.monotonic()
        self.next_status = 0.0

    # ---- physics -------------------------------------------------------------
    def step(self, t: datetime, dt_min: float) -> None:
        et0 = hourly_et0_mm(t) * dt_min / 60
        for z in self.zones.values():
            etc_mm = et0 * KC[z.n] * self.args.drying_factor
            # mm over the wetted area → vol % of the root zone
            z.theta -= etc_mm / WETTED / (ROOT_DEPTH_M * 1000) * 100
            if z.valve_open:
                flow = self.flow(z)
                liters = flow * dt_min
                z.volume_l += liters
                mm = liters * 0.9 / (AREA_M2 * WETTED)
                if "blocked" not in z.faults or random.random() < 0.4:
                    z.theta += mm / (ROOT_DEPTH_M * 1000) * 100
                if z.close_at and t >= z.close_at:
                    self.close_valve(z)
            if z.theta > FC:  # drainage
                z.theta -= (z.theta - FC) * min(1.0, dt_min / 120)
            z.theta = max(WP, z.theta)
            z.deep += (z.theta - z.deep) * min(1.0, dt_min / 90)
            # salts concentrate as the soil dries and are diluted by irrigation
            target_ec = 1.7 + (FC - z.theta) * 0.12
            z.ec += (target_ec - z.ec) * min(1.0, dt_min / 60)

    def flow(self, z: ZoneSim) -> float:
        if z.valve_open:
            base = EXPECTED_FLOW_LPM
            if "blocked" in z.faults:
                base *= 0.4
            if "burst" in z.faults:
                base *= 1.6
            return max(0.0, base + random.gauss(0, 1.0))
        return 3.0 + random.gauss(0, 0.2) if "leak" in z.faults else 0.0

    def pressure(self, z: ZoneSim) -> float:
        # The pressure transducer sits downstream of the zone valve.
        if not z.valve_open:
            return max(0.0, (0.3 if "leak" in z.faults else 0.05) + random.gauss(0, 0.02))
        p = 1.5
        if "blocked" in z.faults:
            p = 2.2
        if "burst" in z.faults:
            p = 0.6
        return max(0.0, p + random.gauss(0, 0.03))

    def readings(self, t: datetime) -> dict[str, list[tuple[str, float]]]:
        temp = air_temperature(t)
        out: dict[str, list[tuple[str, float]]] = {
            CLIMATE_DEVICE: [("gh1-air-t", round(temp, 2)), ("gh1-air-rh", round(air_humidity(temp), 1))]
        }
        for z in self.zones.values():
            n = z.n
            soil_t = 16.5 + 2.5 * math.sin(((t.hour + 1) % 24 - 11) / 24 * 2 * math.pi)
            out[z.device] = [
                (f"gh1-z{n}-moist-a", round(z.theta + 0.5 + random.gauss(0, 0.15), 2)),
                (f"gh1-z{n}-moist-b", round(z.deep - 0.5 + random.gauss(0, 0.15), 2)),
                (f"gh1-z{n}-soil-t", round(soil_t + random.gauss(0, 0.1), 2)),
                (f"gh1-z{n}-ec", round(z.ec + random.gauss(0, 0.03), 2)),
                (f"gh1-z{n}-flow", round(self.flow(z), 2)),
                (f"gh1-z{n}-pres", round(self.pressure(z), 2)),
            ]
        for dev, rs in out.items():
            for i, (k, v) in enumerate(rs):
                if k in self.stuck:
                    rs[i] = (k, self.stuck_values.setdefault(k, v))
        return out

    # ---- valves ----------------------------------------------------------------
    def open_valve(self, z: ZoneSim, duration_s: int, event_id: int | None, now: datetime) -> None:
        # Firmware rule: hard cap of 3 h whatever the command says.
        duration_s = max(1, min(int(duration_s), 3 * 3600))
        z.valve_open = True
        z.close_at = now + timedelta(seconds=duration_s)
        z.event_id = event_id
        z.volume_l = 0.0
        self.pending_states.append((z, {"state": "open", "event_id": event_id}))
        print(f"[valve] zone {z.n} OPEN for {duration_s / 60:.0f} min (event {event_id})")

    def close_valve(self, z: ZoneSim) -> None:
        if not z.valve_open:
            return
        z.valve_open = False
        z.close_at = None
        self.pending_states.append((z, {"state": "closed", "event_id": z.event_id, "volume_l": round(z.volume_l, 1)}))
        print(f"[valve] zone {z.n} CLOSED after {z.volume_l:.0f} L (event {z.event_id})")
        z.event_id = None

    def handle_command(self, actuator_key: str, cmd: dict, now: datetime) -> None:
        z = next((z for z in self.zones.values() if z.valve_key == actuator_key), None)
        if z is None:
            return
        with self.lock:
            if cmd.get("action") == "open":
                if z.valve_open and z.event_id == cmd.get("event_id"):
                    return  # duplicate delivery (QoS 1)
                self.open_valve(z, cmd.get("duration_s", 0), cmd.get("event_id"), now)
            elif cmd.get("action") == "close":
                self.close_valve(z)

    # ---- transport -------------------------------------------------------------
    def http(self, method: str, path: str, body=None):
        headers = {"Content-Type": "application/json"}
        if self.args.token:
            headers["Authorization"] = f"Bearer {self.args.token}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.args.api.rstrip("/") + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")

    def send(self, t: datetime, readings: dict[str, list[tuple[str, float]]]) -> None:
        ts = t.isoformat().replace("+00:00", "Z")
        if self.mqtt:
            for dev, rs in readings.items():
                self.mqtt.publish(f"{PREFIX}/{dev}/telemetry", json.dumps({"ts": ts, "readings": dict(rs)}), qos=1)
        else:
            flat = [{"sensor": k, "value": v, "time": ts} for rs in readings.values() for k, v in rs]
            self._post_readings(flat)

    def _post_readings(self, flat: list[dict]) -> None:
        for i in range(0, len(flat), 4000):
            res = self.http("POST", "/api/ingest", {"readings": flat[i:i + 4000]})
            if res.get("rejected"):
                print(f"[ingest] rejected: {res['rejected'][:3]}", file=sys.stderr)

    def flush_states(self) -> None:
        with self.lock:
            states, self.pending_states = self.pending_states, []
        for z, payload in states:
            if self.mqtt:
                self.mqtt.publish(f"{PREFIX}/{z.device}/actuator/{z.valve_key}/state", json.dumps(payload), qos=1)
            else:
                self.http("POST", f"/api/actuators/{z.valve_key}/state", payload)

    def send_status(self) -> None:
        """Heartbeat of each simulated controller (firmware, Wi-Fi signal, supply voltage, uptime)."""
        if time.monotonic() < self.next_status:
            return
        self.next_status = time.monotonic() + 120
        devices = ["esp32-gh1-climate"] + [z.device for z in self.zones.values()]
        for i, dev in enumerate(devices):
            payload = {"fw": "sim-0.3", "rssi": -58 - 4 * i, "supply_v": round(12.1 + 0.05 * i, 2),
                       "uptime_s": int(time.monotonic() - self.started), "buffered": 0}
            if self.mqtt:
                self.mqtt.publish(f"{PREFIX}/{dev}/status", json.dumps(payload), qos=1)
            else:
                self.http("POST", f"/api/devices/{dev}/status", payload)

    def poll_commands(self, now: datetime) -> None:
        for z in self.zones.values():
            for cmd in self.http("GET", f"/api/devices/{z.device}/commands"):
                self.handle_command(cmd["actuator"], cmd, now)

    def connect_mqtt(self) -> None:
        import paho.mqtt.client as mqtt

        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="oepp-simulator")

        def on_connect(c, userdata, flags, rc, props):
            c.subscribe(f"{PREFIX}/+/actuator/+/cmd", qos=1)
            print("[mqtt] connected")

        def on_message(c, userdata, msg):
            key = msg.topic.split("/")[3]
            try:
                self.handle_command(key, json.loads(msg.payload), datetime.now(timezone.utc))
            except json.JSONDecodeError:
                pass

        client.on_connect = on_connect
        client.on_message = on_message
        if self.args.mqtt_username:
            client.username_pw_set(self.args.mqtt_username, self.args.mqtt_password)
        client.connect(self.args.mqtt_host, self.args.mqtt_port, keepalive=30)
        client.loop_start()
        self.mqtt = client

    # ---- modes -----------------------------------------------------------------
    def backfill(self, hours: float) -> None:
        """Generate history ending 30 min ago; the farm followed a fixed 09:00 routine before the platform."""
        end = datetime.now(timezone.utc) - timedelta(minutes=30)
        t = end - timedelta(hours=hours)
        step = 5.0
        flat: list[dict] = []
        while t < end:
            local_h = (t.hour + 1) % 24
            for z in self.zones.values():
                if local_h == 9 and t.minute < 5 and not z.valve_open and end - t > timedelta(hours=2):
                    z.valve_open, z.close_at, z.volume_l = True, t + timedelta(minutes=45), 0.0
                if z.valve_open and z.close_at and t >= z.close_at:
                    z.valve_open, z.close_at = False, None
            self.step(t, step)
            ts = t.isoformat().replace("+00:00", "Z")
            flat += [{"sensor": k, "value": v, "time": ts} for rs in self.readings(t).values() for k, v in rs]
            t += timedelta(minutes=step)
        for z in self.zones.values():  # backfill must end with the valves closed
            z.valve_open, z.close_at = False, None
        print(f"[backfill] sending {len(flat)} readings over {hours:.0f} h…")
        if self.mqtt:
            print("[backfill] uses HTTP even in MQTT mode", file=sys.stderr)
        self._post_readings(flat)
        # restore a realistic starting point for the live run
        self.zones[1].theta, self.zones[2].theta, self.zones[3].theta = 25.2, 27.6, 28.6

    def run(self) -> None:
        interval = self.args.interval
        last = datetime.now(timezone.utc)
        while True:
            now = datetime.now(timezone.utc)
            try:
                if not self.mqtt:
                    self.poll_commands(now)
                with self.lock:
                    self.step(now, max(0.0, (now - last).total_seconds() / 60))
                    readings = self.readings(now)
                self.flush_states()
                self.send(now, readings)
                self.send_status()
                last = now
                status = " ".join(
                    f"z{z.n}={z.theta:.1f}%{'💧' if z.valve_open else ''}" for z in self.zones.values()
                )
                print(f"[{now:%H:%M:%S}] {status}")
            except (urllib.error.URLError, ConnectionError, TimeoutError) as e:
                print(f"[error] {e}; retrying", file=sys.stderr)
            time.sleep(interval)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000", help="backend URL (HTTP mode and backfill)")
    ap.add_argument(
        "--token", default=os.environ.get("DEVICE_KEY") or os.environ.get("API_TOKEN", ""),
        help="device key of the farm (dk_…, env DEVICE_KEY); printed by `python -m app.seed`",
    )
    ap.add_argument("--mqtt-host", default="", help="use MQTT instead of HTTP")
    ap.add_argument("--mqtt-port", type=int, default=1883)
    ap.add_argument("--mqtt-username", default="")
    ap.add_argument("--mqtt-password", default="")
    ap.add_argument("--interval", type=float, default=15, help="seconds between readings")
    ap.add_argument("--backfill-hours", type=float, default=0, help="send this much history first")
    ap.add_argument("--drying-factor", type=float, default=1.0,
                    help="multiply crop water use (e.g. 20) to see irrigation cycles within minutes")
    ap.add_argument("--fault", action="append",
                    help="inject a fault: leak:<zone>, blocked:<zone>, burst:<zone>, stuck:<sensor-key>")
    ap.add_argument("--wait", type=float, default=60, help="seconds to wait for the backend at start-up")
    args = ap.parse_args()

    sim = Simulator(args)
    deadline = time.time() + args.wait
    while True:
        try:
            sim.http("GET", "/api/health")
            break
        except (urllib.error.URLError, ConnectionError):
            if time.time() > deadline:
                sys.exit(f"backend not reachable at {args.api}")
            time.sleep(2)
    if args.mqtt_host:
        sim.connect_mqtt()
    if args.backfill_hours:
        sim.backfill(args.backfill_hours)
    sim.run()


if __name__ == "__main__":
    main()
