# Smart Irrigation Intelligence Platform (MVP)

IoT platform that monitors commercial greenhouses, works out each irrigation zone's water
requirement and decides **when, where and how much** to irrigate. It detects leaks, clogged
emitters and abnormal pressure, and drives the zone valves, with or without farmer approval.
The first target is greenhouse tomatoes in the Souss-Massa region of Morocco; cucumber and
pepper profiles are included.

```
 ESP32 / PLC ──MQTT──▶ Mosquitto ──▶ worker ──▶ PostgreSQL + TimescaleDB ◀── FastAPI ◀── React dashboard
 (sensors, valve) ◀── valve commands ───────────┘      intelligence engine ──┘   (approve / irrigate)
```

| Folder | Content |
|---|---|
| `backend/` | FastAPI API, intelligence engine (`app/intelligence`, pure Python), MQTT worker, tests |
| `frontend/` | React + TypeScript dashboard (Vite, Recharts) |
| `simulator/` | Simulated greenhouse and controllers, for demos and development (HTTP or MQTT) |
| `firmware/` | ESP32 zone-controller firmware (Arduino) |
| `deploy/` | Mosquitto configuration |
| `docker-compose.yml` | Whole stack, with an optional `demo` profile |

## Quick start

### With Docker (complete stack)

```bash
docker compose --profile demo up --build
```

Open <http://localhost:8080>. The `demo` profile creates a demo farm: one greenhouse with
three tomato zones planted on different dates. It also starts a simulator that replays 48 h
of history and then publishes live readings over MQTT every 15 s. Without `--profile demo`
you get an empty platform ready for real devices. The API documentation is at
<http://localhost:8000/docs>.

### Without Docker (development)

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.seed                      # SQLite file irrigation.db by default
uvicorn app.main:app --reload           # API on :8000
python -m app.worker                    # engine every 5 min (ENGINE_INTERVAL_S)
```

```bash
cd simulator && python simulate.py --backfill-hours 48 --drying-factor 20
```

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173, proxies /api to :8000
```

Without a broker, the simulator works over HTTP: it posts readings and polls its valve
commands. Use `--drying-factor 20` to see irrigation cycles within minutes. Use
`--fault leak:2`, `--fault blocked:1`, `--fault burst:1` or `--fault stuck:gh1-z3-ec` to
trigger the anomaly detectors.

### Tests

```bash
cd backend && pytest                                  # 38 tests, SQLite in memory
TEST_DATABASE_URL=postgresql+psycopg://user@host/db_test pytest   # same tests on PostgreSQL
```

## How the irrigation decision is made

The engine (`backend/app/intelligence/`) follows FAO-56 and is deliberately explainable:
every recommendation comes with its reasons, and the dashboard shows them.

1. **Greenhouse ET₀.** Hargreaves-Samani on the 24 h min/max air temperature inside the
   greenhouse. Extraterrestrial radiation comes from the farm's latitude and the date. The
   result is scaled by a per-greenhouse `et_factor`: about 0.7 under plastic, to be
   calibrated with drainage measurements. If a pyranometer is added, `et0_radiation`
   (A·Rs/λ + B·VPD) is ready to use.
2. **Crop.** Kc and root depth follow the crop curve (initial → development → mid → late),
   computed from the zone's planting date. ETc = Kc · ET₀.
3. **Root-zone water balance.**
   - Total available water: TAW = 1000·(θFC − θWP)·Zr.
   - Stress threshold: RAW = p·TAW, with p adjusted for evaporative demand.
   - Depletion: Dr = 1000·(θFC − θ)·Zr, from the zone's soil-moisture sensors.
4. **Decision.** Irrigate when Dr reaches the zone's trigger. The default is 20 % of TAW,
   because greenhouse drip works best with frequent doses well before stress. The trigger
   is capped at RAW; past RAW the crop is stressed and the urgency becomes *critical*. If
   the soil is still moist, the engine estimates the hours until the next irrigation.
5. **Dose.**
   - Net = Dr, which brings the soil back to field capacity.
   - Gross = net ÷ (efficiency · (1 − LR)). LR is the leaching fraction (Rhoades formula):
     it uses the irrigation-water EC and is raised to at least 20 % when the root-zone EC
     exceeds the crop's salinity threshold.
   - Litres = gross · area · wetted fraction.
   - Doses longer than the zone's `max_pulse_min` are split into pulses, so the water
     stays in the root zone instead of draining below it.
6. **Guards.**
   - If an irrigation large enough to raise moisture by ≥ 1 point produced < 30 % of the
     expected rise, the zone goes on *hold* instead of being irrigated again.
   - Each zone has a daily volume cap.
   - A single command lasts at most 180 min.
   - An irrigation already running blocks a new one.

The default crop parameters are FAO-56/FAO-29 values (adapted to drip in greenhouses).
**They must be calibrated per variety, soil and greenhouse before the recommendations are
trusted in production.** Field capacity and wilting point, in particular, should come from
a soil analysis of each zone.

## Automation modes (per zone)

| Mode | Behaviour |
|---|---|
| `manual` | Recommendations only; the farmer irrigates by hand or from the dashboard. Fixed schedules still run, but are skipped when the soil is already at field capacity. |
| `approval` (default) | The farmer approves (optionally changing the duration) or rejects each recommendation; approval sends the valve command. |
| `auto` | The worker executes recommendations itself, within the safety limits. |

Valve commands go through an outbox (`device_commands`). They are published over MQTT, or
kept for controllers that poll over HTTP. Every command carries an `event_id`, so a
redelivered command is ignored. The controller closes the valve by itself when the
duration elapses, even if the network is down. A command that is not acknowledged within
5 min is marked failed. When a burst pipe (flow above 130 % of expected) or overpressure is
detected during an irrigation, the valve is closed automatically. This happens in
`approval` and `auto` modes.

## Anomaly detection

| Alert | Rule |
|---|---|
| `leak` | flow > 0.5 L/min for 3 consecutive readings with the valve closed |
| `high_flow` | flow > 130 % of expected (emitters × emitter flow) → automatic stop |
| `blocked_emitters` | flow < 60 % of expected with normal pressure |
| `low_flow` | flow < 60 % of expected with low pressure (pump, filter, supply) |
| `low_pressure` / `high_pressure` | outside the zone's min/max with the valve open (high → automatic stop) |
| `excess_consumption` | water applied today > 150 % of the crop requirement |
| `no_moisture_response` | soil moisture did not respond to an irrigation |
| `sensor_stuck` / `sensor_offline` | identical readings for 2 h / no reading for 30 min |

Readings outside physical ranges, readings timestamped in the future, and duplicate readings
are rejected at ingestion. Alerts are deduplicated per zone and type. Hydraulic and sensor
alerts resolve themselves once the condition has been gone for 10 minutes.

## MQTT contract

```
oepp/{device_id}/telemetry                     {"ts": "...Z", "readings": {"<sensor key>": value, ...}}
oepp/{device_id}/actuator/{valve_key}/state    {"state": "open|closed", "event_id": 42, "volume_l": 315.2}
oepp/{device_id}/actuator/{valve_key}/cmd      {"action": "open", "duration_s": 900, "event_id": 42, "command_id": 7}
```

Units: soil moisture in % volumetric, temperatures in °C, humidity in %, EC in dS/m, flow
in L/min, pressure in bar. HTTP equivalents, for gateways without MQTT:

- `POST /api/ingest`
- `POST /api/actuators/{key}/state`
- `GET /api/devices/{device_id}/commands`

## Main API

| | |
|---|---|
| `GET /api/overview` | farms → greenhouses → zones with latest readings, recommendation, alerts |
| `GET /api/zones/{id}/summary` | everything the zone page needs |
| `GET /api/timeseries?metric=&zone_id=\|greenhouse_id=&hours=&bucket_min=` | bucketed series (mean, min, max) |
| `POST /api/zones/{id}/recommendations` | compute a recommendation now |
| `POST /api/recommendations/{id}/approve` · `/reject` | farmer decision (approve can change the duration) |
| `POST /api/zones/{id}/irrigate` · `/stop` | manual irrigation |
| `GET/POST /api/zones/{id}/schedules` | fixed schedules |
| `GET /api/alerts` · `POST /api/alerts/{id}/acknowledge` · `/resolve` | alerts |
| `GET /api/analytics/water?days=` | water applied vs. requirement per zone and day |
| `POST /api/farms`, `/greenhouses`, `/zones`, `/sensors`, `/actuators`, `/crop-profiles`, `/zones/{id}/plants` | set-up |

If `API_TOKEN` is set, every write request needs `Authorization: Bearer <token>`. Reads
stay open, which is acceptable on a farm network only.

## Data storage

On PostgreSQL with the TimescaleDB extension, `measurements` becomes a hypertable on
start-up. Chunks older than 7 days are compressed, and raw readings are kept for 2 years.
Without TimescaleDB, plain PostgreSQL works, and SQLite is used for development and tests.
Tables are created on start-up; add Alembic migrations before the first production schema
change.

## What is verified and what is not

- Verified here:
  - the 38 backend tests pass on SQLite and on PostgreSQL 16;
  - the full loop has been run end to end: simulator → MQTT → worker → database → engine →
    approval → valve command over MQTT → simulated valve → measured volume;
  - the leak detector fires on simulated data;
  - the dashboard builds and has been checked in a browser.
- **Not verified:**
  - the TimescaleDB hypertable/compression step (the extension was not available in the
    test environment);
  - the Docker images and `docker compose` (no Docker daemon available);
  - the ESP32 firmware on real hardware (it compiles for ESP32 with Arduino core 2.0.9);
  - the agronomic defaults against field data.

## Next steps

1. Pilot on one greenhouse: calibrate the probes, soil hydraulic properties and
   `et_factor`, then compare recommendations with the farmer's practice for 2–4 weeks in
   `manual` mode before enabling `approval`.
2. Users and authentication (farm owner, technician), multi-farm access control, TLS and
   per-device credentials on the broker.
3. Notifications by SMS / WhatsApp for critical alerts; French and Arabic UI.
4. Fertigation (EC/pH of the nutrient solution), drainage measurement to close the water
   balance, and weather forecasts to anticipate demand.
5. Learned models on top of the rules: per-zone ET calibration from sensor response, anomaly
   detection from flow/pressure signatures, and yield prediction (long-term vision).
