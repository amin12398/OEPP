# ESP32 zone controller

`esp32_zone_controller/` is the reference firmware for one irrigation zone: two capacitive
soil-moisture probes, a DS18B20 soil thermometer, an EC probe, a pulse flow meter, a pressure
transducer and a relay driving the zone's solenoid valve. It speaks the MQTT contract
described in `backend/app/mqtt.py`.

> **Status: compiles, not yet tested on hardware.** It builds for `esp32:esp32:esp32` with
> Arduino-ESP32 core 2.0.9, PubSubClient 2.8, ArduinoJson 7.4, OneWire 2.3.8 and
> DallasTemperature 4.1 (56 % flash, 14 % RAM). The core 3.x watchdog branch has not been
> compiled. Bench-test the valve logic (open, timed close, close on command, Wi-Fi loss while
> open) with the relay disconnected from the solenoid before installing it in a greenhouse.

## Build

1. Arduino IDE 2 or `arduino-cli` with the **esp32 by Espressif** core (2.0.x verified, 3.x supported).
2. Libraries: PubSubClient, ArduinoJson (7.x), OneWire, DallasTemperature.
3. `cp config.example.h config.h`, then set Wi-Fi, broker, the device/sensor keys
   (they must match what is registered in the platform) and the calibration constants.
4. Board "ESP32 Dev Module", upload.

## Calibrating the moisture probes

Capacitive probes report a raw value, not water content. For each soil type, take soil
samples next to the probe at two moisture levels, measure their volumetric water content
(gravimetric method × bulk density, or a reference TDR probe) and note the raw readings.
Put the two pairs in `MOIST_RAW_DRY/WET` and `MOIST_VWC_DRY/WET`. Field capacity and
wilting point configured for the zone in the platform must be in the same units (% vol).

## Industrial PLC

A PLC can replace the ESP32 as long as it (or an edge gateway next to it) publishes the same
telemetry/state topics and obeys the command topic, or uses the HTTP equivalents
(`POST /api/ingest`, `POST /api/actuators/{key}/state`, `GET /api/devices/{id}/commands`).
