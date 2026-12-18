/*
 * OEPP irrigation zone controller (ESP32, Arduino core 2.x or 3.x)
 *
 * Reads the root-zone and hydraulic sensors of one irrigation zone, publishes them over MQTT,
 * and drives the zone's solenoid valve on commands from the platform.
 *
 * Libraries: PubSubClient (Nick O'Leary), ArduinoJson 7, OneWire, DallasTemperature.
 *
 * Safety rules implemented here, independent of the network:
 *   - the valve is closed at boot and after a watchdog reset;
 *   - every "open" carries a duration and the controller closes the valve itself when it
 *     elapses (capped at MAX_OPEN_S), even if Wi-Fi or the broker is down;
 *   - a repeated command with the same event_id is ignored (MQTT QoS 1 may redeliver).
 *
 * Wiring (adapt to your board):
 *   GPIO 34, 35  capacitive soil moisture A (15 cm) and B (30 cm) - analog
 *   GPIO 32      EC probe analog output
 *   GPIO 33      pressure transducer (through a 2:3 divider)
 *   GPIO 27      flow meter pulse output (interrupt, internal pull-up)
 *   GPIO 4       DS18B20 soil temperature (4.7 kΩ pull-up)
 *   GPIO 26      relay driving the 24 VAC solenoid valve (active HIGH)
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <esp_task_wdt.h>
#include <time.h>
#include "config.h"

constexpr int PIN_MOIST_A = 34;
constexpr int PIN_MOIST_B = 35;
constexpr int PIN_EC = 32;
constexpr int PIN_PRESSURE = 33;
constexpr int PIN_FLOW = 27;
constexpr int PIN_ONEWIRE = 4;
constexpr int PIN_VALVE = 26;

WiFiClient net;
PubSubClient mqtt(net);
OneWire oneWire(PIN_ONEWIRE);
DallasTemperature soilTemp(&oneWire);

volatile uint32_t flowPulses = 0;
void IRAM_ATTR onFlowPulse() { flowPulses++; }

struct Valve {
  bool open = false;
  uint32_t openedAtMs = 0;
  uint32_t durationMs = 0;
  long eventId = -1;
  uint32_t pulsesAtOpen = 0;
} valve;

String topic(const char* suffix) { return String(MQTT_PREFIX) + "/" + DEVICE_ID + "/" + suffix; }
String valveTopic(const char* suffix) { return topic("actuator/") + VALVE_KEY + "/" + suffix; }

float averageAnalog(int pin, int samples = 16) {
  uint32_t sum = 0;
  for (int i = 0; i < samples; i++) { sum += analogRead(pin); delay(2); }
  return float(sum) / samples;
}

float moistureVwc(int pin) {
  float raw = averageAnalog(pin);
  float frac = (raw - MOIST_RAW_DRY) / float(MOIST_RAW_WET - MOIST_RAW_DRY);
  return constrain(MOIST_VWC_DRY + frac * (MOIST_VWC_WET - MOIST_VWC_DRY), 0.0f, 100.0f);
}

float pressureBar() {
  float volts = analogReadMilliVolts(PIN_PRESSURE) / 1000.0f * PRESSURE_DIVIDER;
  return constrain((volts - 0.5f) / 4.0f * PRESSURE_MAX_BAR, 0.0f, PRESSURE_MAX_BAR);
}

float ecDsM(float soilTempC) {
  float volts = analogReadMilliVolts(PIN_EC) / 1000.0f;
  float ec25 = volts * EC_K / (1.0f + 0.0191f * (soilTempC - 25.0f));  // temperature compensation
  return max(0.0f, ec25);
}

void publishValveState(const char* state) {
  JsonDocument doc;
  doc["state"] = state;
  if (valve.eventId >= 0) doc["event_id"] = valve.eventId;
  if (strcmp(state, "closed") == 0) {
    doc["volume_l"] = (flowPulses - valve.pulsesAtOpen) / FLOW_PULSES_PER_L;
  }
  char buf[160];
  serializeJson(doc, buf);
  mqtt.publish(valveTopic("state").c_str(), buf, true);
}

void openValve(uint32_t durationS, long eventId) {
  if (valve.open && eventId == valve.eventId) return;  // duplicate delivery
  durationS = min<uint32_t>(durationS, MAX_OPEN_S);
  if (durationS == 0) return;
  valve.open = true;
  valve.openedAtMs = millis();
  valve.durationMs = durationS * 1000UL;
  valve.eventId = eventId;
  valve.pulsesAtOpen = flowPulses;
  digitalWrite(PIN_VALVE, HIGH);
  publishValveState("open");
}

void closeValve() {
  digitalWrite(PIN_VALVE, LOW);  // always drive LOW, even if we think it is already closed
  if (!valve.open) return;
  valve.open = false;
  publishValveState("closed");
  valve.eventId = -1;
}

void onMessage(char* t, byte* payload, unsigned int len) {
  JsonDocument doc;
  if (deserializeJson(doc, payload, len)) return;
  const char* action = doc["action"] | "";
  if (strcmp(action, "open") == 0) openValve(doc["duration_s"] | 0, doc["event_id"] | -1L);
  else if (strcmp(action, "close") == 0) closeValve();
}

void ensureConnected() {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) { delay(250); esp_task_wdt_reset(); }
    if (WiFi.status() != WL_CONNECTED) return;
  }
  if (!mqtt.connected()) {
    String will = topic("status");
    if (mqtt.connect(DEVICE_ID, MQTT_USER, MQTT_PASSWORD, will.c_str(), 1, true, "offline")) {
      mqtt.publish(will.c_str(), "online", true);
      mqtt.subscribe(valveTopic("cmd").c_str(), 1);
      publishValveState(valve.open ? "open" : "closed");
    }
  }
}

void publishTelemetry(float flowLpm) {
  soilTemp.requestTemperatures();
  float tSoil = soilTemp.getTempCByIndex(0);
  bool tOk = tSoil > -100;

  JsonDocument doc;
  time_t now = time(nullptr);
  if (now > 1700000000) {  // NTP synced: send our own timestamp
    char iso[25];
    strftime(iso, sizeof iso, "%Y-%m-%dT%H:%M:%SZ", gmtime(&now));
    doc["ts"] = iso;
  }
  JsonObject r = doc["readings"].to<JsonObject>();
  r[SENSOR_MOIST_A] = moistureVwc(PIN_MOIST_A);
  r[SENSOR_MOIST_B] = moistureVwc(PIN_MOIST_B);
  if (tOk) r[SENSOR_SOIL_T] = tSoil;
  r[SENSOR_EC] = ecDsM(tOk ? tSoil : 25.0f);
  r[SENSOR_FLOW] = flowLpm;
  r[SENSOR_PRESSURE] = pressureBar();

  char buf[512];
  serializeJson(doc, buf);
  mqtt.publish(topic("telemetry").c_str(), buf);
}

void setup() {
  pinMode(PIN_VALVE, OUTPUT);
  digitalWrite(PIN_VALVE, LOW);  // fail-safe: closed at boot
  pinMode(PIN_FLOW, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOW), onFlowPulse, FALLING);
  analogReadResolution(12);
  soilTemp.begin();

#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t wdt = {.timeout_ms = 30000, .idle_core_mask = 0, .trigger_panic = true};
  esp_task_wdt_reconfigure(&wdt);
#else
  esp_task_wdt_init(30, true);
#endif
  esp_task_wdt_add(nullptr);

  WiFi.mode(WIFI_STA);
  configTime(0, 0, "pool.ntp.org");
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setBufferSize(1024);
  mqtt.setCallback(onMessage);
}

void loop() {
  static uint32_t lastTelemetry = 0, lastPulses = 0, lastFlowMs = 0;
  esp_task_wdt_reset();

  // Local fail-safe: close on schedule whatever the network state.
  if (valve.open && millis() - valve.openedAtMs >= valve.durationMs) closeValve();

  ensureConnected();
  mqtt.loop();

  if (millis() - lastTelemetry >= TELEMETRY_PERIOD_MS) {
    uint32_t pulses = flowPulses;
    float minutes = (millis() - lastFlowMs) / 60000.0f;
    float flowLpm = minutes > 0 ? (pulses - lastPulses) / FLOW_PULSES_PER_L / minutes : 0;
    lastPulses = pulses;
    lastFlowMs = millis();
    lastTelemetry = millis();
    if (mqtt.connected()) publishTelemetry(flowLpm);
  }
  delay(20);
}
