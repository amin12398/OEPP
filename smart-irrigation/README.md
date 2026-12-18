# Smart Irrigation Intelligence Platform (MVP)

IoT platform that monitors commercial greenhouses, works out each irrigation zone's water
requirement and decides **when, where and how much** to irrigate. It detects leaks, clogged
emitters and abnormal pressure, and drives the zone valves, with or without farmer approval.
The first target is greenhouse tomatoes in the Souss-Massa region of Morocco; cucumber,
pepper and strawberry profiles are included. The dashboard is in French, Arabic (right to
left) and English; farmers sign in with their own accounts and get critical alerts by SMS or
WhatsApp.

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
cp .env.example .env          # then change every value marked CHANGE
docker compose --profile demo up --build
```

Open <http://localhost:8090> and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`
(`admin@oepp.local` / `demo-password-change-me` if you skipped the copy). The `demo` profile creates a demo farm: one greenhouse with
three tomato zones planted on different dates. It also starts a simulator that replays 48 h
of history and then publishes live readings over MQTT every 15 s. Without `--profile demo`
you get an empty platform ready for real devices; create the first administrator with:

```bash
docker compose run --rm backend python -m app.manage create-user you@example.ma "Your Name" --admin
```

The API documentation is at <http://localhost:8010/docs>; controllers reach the broker on
port 1884. If one of these ports (8090, 8010, 1884) is already used on your computer, change
`WEB_HOST_PORT`, `API_HOST_PORT` or `MQTT_HOST_PORT` in `.env`.

### Without Docker (development)

```bash
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
python -m app.seed                      # SQLite file irrigation.db by default; prints the
                                        # admin password and device key it generates
uvicorn app.main:app --reload           # API on :8000
python -m app.worker                    # engine every 5 min (ENGINE_INTERVAL_S)
```

```bash
cd simulator && DEVICE_KEY=dk_... python simulate.py --backfill-hours 48 --drying-factor 20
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
cd backend && pytest                                  # 60 tests, SQLite in memory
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

| `air_temperature_high` / `_low` | 3 readings in a row outside the greenhouse's air-temperature band |
| `soil_moisture_low` (critical) | zone moisture (mean of its probes) 3 readings in a row below the stress threshold FC − p·(FC − WP) |
| `soil_moisture_high` | zone moisture 3 readings in a row more than 1 point above field capacity |

Readings outside physical ranges, readings timestamped in the future, and duplicate readings
are rejected at ingestion; rejections are counted per sensor (see *Farm operations*). Alerts
are deduplicated per zone and type. Hydraulic and sensor alerts resolve themselves once the
condition has been gone for 10 minutes; band alerts as soon as the readings are back.

The air-temperature band is **empty by default**: no temperature alert is raised until the
farm's agronomist sets it for the crop and variety (the demo greenhouse has 10–35 °C as an
example). The soil-moisture thresholds come from the zone's own field capacity, wilting point
and the crop profile's depletion fraction; no other agronomic threshold is built in.

## Farm operations

- **Farm, greenhouse, zone and sensor dashboards**: the overview has one status line per
  farm (water source, controllers online, emergency stop); `/greenhouses/{id}` shows the
  climate against its band, every zone, and the state of each sensor.
- **Crop cycles**: a zone has one open cycle at a time (crop, variety, transplanting date,
  plant count); closing it records the yield. Opening a cycle sets the zone's crop and
  planting date. The **growth stage** can be set by hand when the crop is ahead or behind
  the calendar; it then sets Kc and root depth.
- **Devices**: controllers are registered on first contact and send a heartbeat
  (`oepp/{device_id}/status` or `POST /api/devices/{device_id}/status`: firmware, Wi-Fi
  signal, supply voltage, uptime, buffered readings). A controller is offline after 30 min of
  silence, or at once on an MQTT last-will `{"online": false}`.
- **Calibration**: offset, gain + offset, or two reference points (e.g. dry and wet soil
  samples measured in the lab). It applies to readings received afterwards; the raw value is
  kept next to the corrected one.
- **Data quality**: per sensor, readings received vs. expected (from the controller's
  sampling period), largest gap and refused readings.
- **Emergency stop** (manager): closes every valve of the farm, cancels queued commands,
  cancels requested irrigations and pauses automatic mode and schedules until someone
  resumes. Every member with a phone gets an SMS/WhatsApp message.
- **Recommendation feedback**: a rejection carries a reason (soil still wet, already
  irrigated, sensor doubt…) and an optional comment; an approval with a changed duration is
  counted as adjusted. The history shows acceptance and reasons per zone and farm. Feedback is
  reviewed with the agronomist; it does not retrain anything.
- **Analytics**: water per zone and day, per m² and per plant, irrigation frequency and
  duration, 14-day trend, with the share of the volume measured by flow meters (the rest is
  calculated from emitters × flow × time).
- **Weather and forecast**: the worker fetches, every hour, the last 7 days and the next 3
  from Open-Meteo for each farm's coordinates (FAO-56 ET0, temperatures, radiation, rain).
  These are model values, not measurements: they are used **only** when a greenhouse has no
  air-temperature data (indoor ET0 = outside ET0 × `et_factor`, confidence "medium"), and for
  the 3-day projection of each zone's water need. `WEATHER_PROVIDER=none` turns it off.
- **Audit log** (owner): who changed which setting, approved, started or stopped which
  irrigation, calibrated which sensor, and from which address.
- **SaaS**: customer organizations, pricing plans (zone and farm limits, price per zone and
  season) and subscriptions, managed by platform admins; owners see their plan and usage.
  Creating a zone beyond the active plan's limit is refused (HTTP 402). Farms without an
  organization or subscription are not limited.
- **Notifications**: optionally an SMS/WhatsApp when an irrigation finishes (volume and
  duration).

## Accounts and access

Every request is made by one of three kinds of caller:

| Caller | How it authenticates | What it can do |
|---|---|---|
| User | `POST /api/auth/login` → `Authorization: Bearer <session token>` (7 days by default) | what their role allows, on the farms they belong to |
| Device | `Authorization: Bearer dk_…` (a device key, created per farm in *Settings → Device keys*) | send readings and valve states, read its commands, for its own farm only |
| Integration | `Authorization: Bearer $API_TOKEN` (optional) | everything |

Roles are per farm:

| Role | Can |
|---|---|
| `viewer` | see the farm, acknowledge alerts |
| `manager` | + approve or reject recommendations, irrigate, change zone settings and schedules, resolve alerts, manage device keys |
| `owner` | + manage the team, rename the farm, delete greenhouses and zones |

Platform administrators (`is_admin`) see every farm and are the only ones who create farms
and crop profiles. A farm the caller does not belong to answers 404, as if it did not exist.

- Passwords are hashed with scrypt; sign-in is limited to 8 failures per 15 min per address.
- Session tokens are signed with `SECRET_KEY`. **Set it in production**: without it a random
  key is generated at start-up and everyone is signed out on each restart. *Sign out of all
  devices* revokes every token of a user.
- Device keys are stored as hashes and shown once. A revoked key stops working at once.
- Command line, for when nobody can sign in yet:

```bash
python -m app.manage create-user you@example.ma "Your Name" --admin
python -m app.manage create-user tech@example.ma "Technician" --farm 1 --role manager
python -m app.manage set-password you@example.ma
python -m app.manage device-key 1 "Gateway greenhouse A"
```

Passwords are read from the `PASSWORD` variable or asked for. The firmware talks MQTT only:
device keys cover HTTP. Protect the broker itself with TLS and a password file
(see `deploy/mosquitto/mosquitto.conf`) before connecting it to the internet.

## Notifications (SMS / WhatsApp)

Each user chooses in *Settings → Profile and alerts* their mobile number, the channels (SMS,
WhatsApp), the lowest severity that should reach them (critical by default), and whether to
be told when an irrigation waits for their approval. Messages are written in the user's
language and link back to the zone (`PUBLIC_URL`).

- Messages go through an outbox that the worker empties every 5 s. A failed send is retried
  after 1, 5 and 15 min, then marked failed; the user sees the last messages and their status.
- A new alert or a rise in severity sends a message; the same alert does not repeat. An
  approval request is sent once per zone every 3 h. Each user gets at most
  `NOTIFY_MAX_PER_HOUR` (6) messages an hour; the rest are recorded as skipped.
- Providers, per channel (`SMS_PROVIDER`, `WHATSAPP_PROVIDER`):
  - `console` (default): messages are only written to the worker log;
  - `twilio`: SMS and WhatsApp, with `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`,
    `TWILIO_FROM` (number or `MG…` messaging service) and `TWILIO_WHATSAPP_FROM`;
  - `whatsapp_cloud`: Meta's WhatsApp Cloud API, with `WHATSAPP_CLOUD_TOKEN` and
    `WHATSAPP_PHONE_NUMBER_ID`.
- WhatsApp only delivers free-form text within 24 h of the farmer's last message to your
  number. Outside that window it requires pre-approved message templates, which are not
  implemented yet: until then, use SMS for critical alerts, or ask farmers to message the
  number once.

## Languages

The dashboard is in French (default), Arabic and English; each user picks a language, which
is also used for their SMS. Arabic switches the whole layout to right to left. Texts written by
the server (recommendation reasons, alert messages, errors) are stored as codes and worded
when read, in the language of the request's `Accept-Language` header, so changing language
also translates past recommendations and alerts. Numbers use the decimal comma in French
and Arabic.

## Exports

*Settings → Exports* downloads CSV files (UTF-8 with BOM, so Excel opens them correctly):

- `GET /api/exports/irrigation.csv?days=` — every irrigation: zone, start and end, planned
  and measured volume, source, who decided;
- `GET /api/exports/water.csv?days=` — water applied against crop requirement, per zone and
  day.

## MQTT contract

```
oepp/{device_id}/telemetry                     {"ts": "...Z", "readings": {"<sensor key>": value, ...}}
oepp/{device_id}/actuator/{valve_key}/state    {"state": "open|closed", "event_id": 42, "volume_l": 315.2}
oepp/{device_id}/actuator/{valve_key}/cmd      {"action": "open", "duration_s": 900, "event_id": 42, "command_id": 7}
```

oepp/{device_id}/status                        {"fw": "1.2.0", "rssi": -67, "supply_v": 12.3, "uptime_s": 86400, "buffered": 0}

Units: soil moisture in % volumetric, temperatures in °C, humidity in %, EC in dS/m, pH, flow
in L/min, pressure in bar. HTTP equivalents, for gateways without MQTT:

- `POST /api/ingest`
- `POST /api/actuators/{key}/state`
- `GET /api/devices/{device_id}/commands`
- `POST /api/devices/{device_id}/status`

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
| `PATCH /api/zones/{id}` · `DELETE /api/schedules/{id}` | zone settings, schedules |
| `POST /api/auth/login` · `GET/PATCH /api/auth/me` · `POST /api/auth/password` | account |
| `GET/POST/PATCH/DELETE /api/farms/{id}/members` | farm team (owner) |
| `GET/POST/DELETE /api/farms/{id}/device-keys` | device keys (manager) |
| `GET/POST /api/users`, `PATCH /api/users/{id}` | user administration (platform admin) |
| `GET /api/exports/irrigation.csv` · `/water.csv` | CSV exports |
| `GET /api/greenhouses/{id}/summary` | greenhouse dashboard: climate, band, zones, sensors |
| `GET/POST /api/zones/{id}/cycles` · `POST /api/cycles/{id}/close` | crop cycles |
| `GET /api/zones/{id}/forecast` | next 3 days of water need (estimate) |
| `GET /api/zones/{id}/recommendation-history` · `/api/farms/{id}/recommendation-history` | decisions and feedback |
| `GET /api/farms/{id}/analytics?days=` | zone comparison, per m² / per plant, frequency, trends |
| `GET /api/farms/{id}/weather` · `POST …/weather/refresh` | outside weather (observed and forecast) |
| `GET /api/farms/{id}/devices` · `POST/PATCH/DELETE /api/devices` | controller registry and health |
| `GET/POST /api/sensors/{id}/calibrations` | sensor calibration |
| `GET /api/farms/{id}/data-quality?hours=` | completeness, gaps, refused readings |
| `POST /api/farms/{id}/emergency-stop` · `/resume` | emergency stop (manager) |
| `GET /api/farms/{id}/audit` | audit log (owner) |
| `GET/POST /api/plans`, `/api/organizations`, `…/subscriptions`, `…/usage` | SaaS administration |

Every endpoint needs a caller (see *Accounts and access*), except `/api/health` and
`/api/auth/login`.

## Data storage

On PostgreSQL with the TimescaleDB extension, `measurements` becomes a hypertable on
start-up. Chunks older than 7 days are compressed, and raw readings are kept for 2 years.
Without TimescaleDB, plain PostgreSQL works, and SQLite is used for development and tests.
Tables are created on start-up, and columns added by a new release are added to existing
tables (`ALTER TABLE … ADD COLUMN`, checked on PostgreSQL 16 from the previous release's
schema). This does not change existing columns or add foreign keys to old tables: move to
Alembic migrations before the first production schema change that needs more.

## What is verified and what is not

- Verified here:
  - the 73 backend tests pass on SQLite and on PostgreSQL 16 (accounts, roles and farm
    isolation, device keys, translations, notifications, exports, crop cycles, heartbeats,
    calibration, data quality, emergency stop, feedback, plan limits, weather fallback and
    forecast, band alerts included); an existing database of the previous release was
    upgraded in place;
  - the full loop has been run end to end: simulator → MQTT → worker → database → engine →
    approval → valve command over MQTT → simulated valve → measured volume;
  - the leak detector fires on simulated data;
  - the dashboard builds and has been checked in a browser in French and Arabic (sign-in,
    overview, zone page and settings, settings tabs, mobile width; greenhouse, devices and
    water pages, emergency stop and resume); the simulator ran with a device key and sent
    heartbeats; test SMS and WhatsApp messages went through the outbox to the console
    provider.
- **Not verified:**
  - the TimescaleDB hypertable/compression step (the extension was not available in the
    test environment);
  - the Docker images and `docker compose` (no Docker daemon available);
  - the ESP32 firmware on real hardware (it compiles for ESP32 with Arduino core 2.0.9);
  - real sending through Twilio or WhatsApp Cloud (no accounts were available here);
  - the Arabic and French wording, which should be reviewed by native speakers and by farmers;
  - the agronomic defaults against field data;
  - the Open-Meteo fetch from a real deployment (the test environment had no access to it;
    the parser and the fallback were tested with sample data).

## Next steps

1. Pilot on one greenhouse: calibrate the probes, soil hydraulic properties and
   `et_factor`, then compare recommendations with the farmer's practice for 2–4 weeks in
   `manual` mode before enabling `approval`.
2. Production hardening: TLS and per-device credentials on the broker, Alembic migrations,
   WhatsApp message templates, password reset by SMS, backups.
3. Fertigation (EC/pH of the nutrient solution, the pH metric is ready), drainage
   measurement to close the water balance, online payment of subscriptions.
4. Learned models on top of the rules: per-zone ET calibration from sensor response, anomaly
   detection from flow/pressure signatures, and yield prediction (long-term vision).
