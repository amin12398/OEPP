from app.intelligence.anomalies import (
    HydraulicWindow, check_consumption, check_hydraulics, check_irrigation_response, check_sensor_flatline,
)


def window(**kw):
    base = dict(valve_open=True, minutes_since_valve_change=10, flow_lpm=[73, 73, 74], pressure_bar=[1.5] * 3,
                expected_flow_lpm=73.3, pressure_min_bar=0.8, pressure_max_bar=2.5)
    base.update(kw)
    return HydraulicWindow(**base)


def kinds(findings):
    return {f.kind for f in findings}


def test_normal_operation_has_no_findings():
    assert check_hydraulics(window()) == []
    assert check_hydraulics(window(valve_open=False, flow_lpm=[0, 0, 0], pressure_bar=[0, 0, 0])) == []


def test_leak_when_flow_with_valve_closed():
    assert kinds(check_hydraulics(window(valve_open=False, flow_lpm=[3, 3.2, 2.9]))) == {"leak"}


def test_single_spike_is_ignored():
    assert check_hydraulics(window(valve_open=False, flow_lpm=[0, 0, 4])) == []


def test_settling_period_is_ignored():
    assert check_hydraulics(window(minutes_since_valve_change=1, flow_lpm=[200] * 3)) == []


def test_burst_pipe():
    assert "high_flow" in kinds(check_hydraulics(window(flow_lpm=[110, 112, 115])))


def test_clogged_emitters_vs_supply_problem():
    assert kinds(check_hydraulics(window(flow_lpm=[30, 31, 30], pressure_bar=[2.0] * 3))) == {"blocked_emitters"}
    assert kinds(check_hydraulics(window(flow_lpm=[30, 31, 30], pressure_bar=[0.4] * 3))) == {"low_flow", "low_pressure"}


def test_high_pressure():
    assert "high_pressure" in kinds(check_hydraulics(window(pressure_bar=[3.1, 3.2, 3.0])))


def test_consumption():
    assert check_consumption(2000, 2500) == []
    assert kinds(check_consumption(5000, 2500)) == {"excess_consumption"}


def test_irrigation_response():
    assert check_irrigation_response(3000, 24.0, 27.5, expected_rise=3.0) == []
    assert kinds(check_irrigation_response(3000, 24.0, 24.3, expected_rise=3.0)) == {"no_moisture_response"}
    # a tiny irrigation is not expected to move the sensors
    assert check_irrigation_response(20, 24.0, 24.0, expected_rise=0.01) == []


def test_flatline():
    assert check_sensor_flatline("s", [21.0] * 12)
    assert not check_sensor_flatline("s", [21.0] * 11 + [21.1])
