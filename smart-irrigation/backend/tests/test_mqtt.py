import json

from app.mqtt import StateMessage, TelemetryMessage, parse_message


def test_telemetry_dict_form():
    m = parse_message("oepp/esp32-a/telemetry", json.dumps({"ts": "2026-12-17T10:00:00Z", "readings": {"s1": 1.5}}).encode())
    assert isinstance(m, TelemetryMessage) and m.device_id == "esp32-a"
    assert m.readings[0].sensor == "s1" and m.readings[0].time.isoformat() == "2026-12-17T10:00:00+00:00"


def test_telemetry_list_form_and_bad_items():
    m = parse_message("oepp/d/telemetry", json.dumps({"readings": [{"sensor": "a", "value": 2}, {"x": 1}]}).encode())
    assert [r.sensor for r in m.readings] == ["a"] and m.readings[0].time is None


def test_state_and_garbage():
    m = parse_message("oepp/d/actuator/v1/state", b'{"state": "open", "event_id": 3}')
    assert isinstance(m, StateMessage) and m.actuator_key == "v1" and m.payload["event_id"] == 3
    assert parse_message("oepp/d/telemetry", b"not json") is None
    assert parse_message("other/d/telemetry", b"{}") is None
