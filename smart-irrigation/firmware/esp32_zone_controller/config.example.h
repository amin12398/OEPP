// Copy to config.h and fill in. config.h is git-ignored: it holds credentials.
#pragma once

#define WIFI_SSID      "farm-wifi"
#define WIFI_PASSWORD  "change-me"

#define MQTT_HOST      "192.168.1.10"
#define MQTT_PORT      1884   // docker compose publishes the broker on 1884 (MQTT_HOST_PORT)
#define MQTT_USER      ""
#define MQTT_PASSWORD  ""
#define MQTT_PREFIX    "oepp"

// Must match the keys registered in the platform (see backend/app/seed.py).
#define DEVICE_ID          "esp32-gh1-z1"
#define VALVE_KEY          "gh1-z1-valve"
#define SENSOR_MOIST_A     "gh1-z1-moist-a"
#define SENSOR_MOIST_B     "gh1-z1-moist-b"
#define SENSOR_SOIL_T      "gh1-z1-soil-t"
#define SENSOR_EC          "gh1-z1-ec"
#define SENSOR_FLOW        "gh1-z1-flow"
#define SENSOR_PRESSURE    "gh1-z1-pres"

// ---- calibration (measure on site) ----
// Capacitive moisture probes: raw ADC in dry air and in saturated soil,
// and the volumetric water content (%) those two points correspond to.
#define MOIST_RAW_DRY      3200
#define MOIST_RAW_WET      1400
#define MOIST_VWC_DRY      5.0
#define MOIST_VWC_WET      45.0
// Flow meter: pulses per litre (e.g. 1" hall-effect meter ≈ 60 pulses/L; check the datasheet).
#define FLOW_PULSES_PER_L  60.0
// Pressure transducer 0.5–4.5 V = 0–PRESSURE_MAX_BAR, read through a 2:3 divider.
#define PRESSURE_MAX_BAR   10.0
#define PRESSURE_DIVIDER   (3.0 / 2.0)
// EC probe: dS/m per volt at 25 °C (from a 1.41 dS/m calibration solution).
#define EC_K               1.0

#define TELEMETRY_PERIOD_MS 30000UL
#define MAX_OPEN_S          (3UL * 3600UL)  // fail-safe: never irrigate more than 3 h per command
