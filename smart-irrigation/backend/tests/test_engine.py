import pytest

from app.intelligence.crop import DEFAULT_CROPS, crop_coefficient, growth_stage, root_depth
from app.intelligence.et0 import et0_hargreaves, extraterrestrial_radiation, vapour_pressure_deficit
from app.intelligence.water_balance import (
    ClimateSummary, ZoneInputs, expected_moisture_rise_pct, leaching_requirement, recommend,
)

TOMATO = DEFAULT_CROPS["tomato"]


def inputs(**kw):
    base = dict(
        crop=TOMATO, days_after_planting=93, latitude_deg=30.07, day_of_year=351, et_factor=0.7,
        area_m2=1000, wetted_fraction=0.6, field_capacity=0.30, wilting_point=0.13,
        emitter_count=2200, emitter_flow_lph=2.0, application_efficiency=0.9,
        climate=ClimateSummary(12, 28, 19, 70), soil_moisture_pct=28.0, water_ec_ds_m=1.2,
    )
    base.update(kw)
    return ZoneInputs(**base)


def test_extraterrestrial_radiation_matches_fao56_example():
    # FAO-56 example 8: 20°S, 3 September (day 246) → Ra = 32.2 MJ m-2 day-1
    assert extraterrestrial_radiation(-20, 246) == pytest.approx(32.2, abs=0.1)


def test_hargreaves_is_positive_and_grows_with_temperature_range():
    ra = extraterrestrial_radiation(30, 180)
    assert 0 < et0_hargreaves(18, 26, ra) < et0_hargreaves(15, 32, ra)


def test_vpd():
    assert vapour_pressure_deficit(25, 100) == pytest.approx(0)
    assert vapour_pressure_deficit(25, 50) == pytest.approx(1.584, abs=0.01)


def test_crop_curve():
    assert crop_coefficient(TOMATO, 0) == TOMATO.kc_ini
    assert crop_coefficient(TOMATO, 50) == pytest.approx(0.6 + 0.5 * (1.15 - 0.6))  # mid-development
    assert crop_coefficient(TOMATO, 100) == TOMATO.kc_mid
    assert crop_coefficient(TOMATO, 500) == TOMATO.kc_end
    assert growth_stage(TOMATO, 10) == "initial"
    assert growth_stage(TOMATO, 100) == "mid_season"
    assert root_depth(TOMATO, 0) == TOMATO.root_depth_min_m
    assert root_depth(TOMATO, 200) == TOMATO.root_depth_max_m


def test_no_irrigation_when_root_zone_is_moist():
    r = recommend(inputs(soil_moisture_pct=28.5))
    assert not r.should_irrigate
    assert r.urgency in ("none", "soon")
    assert r.hours_until_irrigation and r.hours_until_irrigation > 0
    assert r.volume_l == 0


def test_irrigation_when_trigger_reached():
    r = recommend(inputs(soil_moisture_pct=24.0))
    assert r.should_irrigate and r.urgency == "now"
    # depletion = (0.30-0.24)*1000*0.4 m = 24 mm
    assert r.depletion_mm == pytest.approx(24.0)
    assert r.net_mm == pytest.approx(24.0)
    assert r.total_volume_l == pytest.approx(r.gross_mm * 1000 * 0.6, rel=1e-3)
    # pulses never exceed the configured maximum and add up to the total
    assert r.duration_min <= 60
    assert r.volume_l * r.pulses == pytest.approx(r.total_volume_l, rel=1e-3)


def test_critical_when_past_stress_threshold():
    r = recommend(inputs(soil_moisture_pct=19.0))
    assert r.urgency == "critical"


def test_overwet_warning():
    r = recommend(inputs(soil_moisture_pct=34.0))
    assert not r.should_irrigate
    assert any("above field capacity" in w for w in r.warnings)


def test_salinity_raises_leaching_fraction():
    normal = recommend(inputs(soil_moisture_pct=24.0, soil_ec_ds_m=2.0))
    salty = recommend(inputs(soil_moisture_pct=24.0, soil_ec_ds_m=4.0))
    assert salty.leaching_fraction >= 0.2 > normal.leaching_fraction
    assert salty.gross_mm > normal.gross_mm
    assert any("exceeds" in w for w in salty.warnings)


def test_leaching_requirement():
    assert leaching_requirement(None, 2.5) == 0
    assert leaching_requirement(1.2, 2.5) == pytest.approx(1.2 / (12.5 - 1.2))


def test_low_confidence_without_moisture_sensor():
    r = recommend(inputs(soil_moisture_pct=None, hours_since_last_irrigation=48))
    assert r.confidence == "low"
    assert r.depletion_mm > 0


def test_hold_when_previous_irrigation_had_no_effect():
    r = recommend(inputs(soil_moisture_pct=24.0, hours_since_last_irrigation=0.5,
                         moisture_rise_after_last_irrigation_pct=0.2, last_irrigation_volume_l=3600))
    assert r.urgency == "hold" and not r.should_irrigate
    assert any("did not rise" in w for w in r.warnings)


def test_no_hold_after_a_tiny_test_irrigation():
    r = recommend(inputs(soil_moisture_pct=24.0, hours_since_last_irrigation=0.5,
                         moisture_rise_after_last_irrigation_pct=0.0, last_irrigation_volume_l=20))
    assert r.should_irrigate


def test_expected_moisture_rise():
    # 3600 L × 0.9 over 600 m² wetted = 5.4 mm; over a 0.4 m root zone = 1.35 points
    assert expected_moisture_rise_pct(3600, 1000, 0.6, 0.4, 0.9) == pytest.approx(1.35)


def test_higher_demand_means_sooner_irrigation():
    winter = recommend(inputs(soil_moisture_pct=28.0, day_of_year=351, climate=ClimateSummary(10, 24)))
    summer = recommend(inputs(soil_moisture_pct=28.0, day_of_year=180, climate=ClimateSummary(20, 38)))
    assert summer.etc_mm > winter.etc_mm
    assert summer.hours_until_irrigation < winter.hours_until_irrigation
