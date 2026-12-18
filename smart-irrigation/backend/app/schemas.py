from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator

from .db import as_utc

Metric = Literal[
    "soil_moisture", "soil_temperature", "air_temperature", "air_humidity", "ec", "ph", "water_flow",
    "water_pressure",
]
Stage = Literal["initial", "development", "mid_season", "late_season"]
WaterSource = Literal["well", "network", "basin", "mixed"]
RejectionReason = Literal["rain_or_wet", "already_irrigated", "sensor_doubt", "field_work", "water_unavailable",
                          "too_much", "too_little", "other"]
AutomationMode = Literal["manual", "approval", "auto"]
# SQLite returns naive datetimes; every timestamp leaving the API is explicit UTC.
UTCDateTime = Annotated[datetime, AfterValidator(as_utc)]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- hierarchy -------------------------------------------------------------

class FarmIn(BaseModel):
    name: str
    region: str | None = None
    latitude: float = Field(30.4, ge=-90, le=90)
    longitude: float = Field(-9.6, ge=-180, le=180)
    timezone: str = "Africa/Casablanca"
    water_source: WaterSource | None = None
    organization_id: int | None = None


class FarmOut(FarmIn, ORM):
    id: int
    paused_at: UTCDateTime | None = None
    paused_by: str | None = None


class GreenhouseIn(BaseModel):
    farm_id: int
    name: str
    area_m2: float = Field(0, ge=0)
    cover_type: str = "polyethylene"
    et_factor: float = Field(0.7, gt=0, le=1.2)
    water_ec_ds_m: float | None = Field(None, ge=0, le=20)
    # Air temperature band set by the agronomist; no alert is raised while it is empty.
    air_temp_min_c: float | None = Field(None, ge=-10, le=50)
    air_temp_max_c: float | None = Field(None, ge=0, le=60)


class GreenhouseOut(GreenhouseIn, ORM):
    id: int


class CropProfileIn(BaseModel):
    crop: str
    variety: str = "generic"
    kc_ini: float = Field(gt=0, le=2)
    kc_mid: float = Field(gt=0, le=2)
    kc_end: float = Field(gt=0, le=2)
    stage_ini_days: int = Field(gt=0)
    stage_dev_days: int = Field(gt=0)
    stage_mid_days: int = Field(gt=0)
    stage_late_days: int = Field(gt=0)
    root_depth_min_m: float = Field(gt=0, le=3)
    root_depth_max_m: float = Field(gt=0, le=3)
    depletion_fraction: float = Field(gt=0, lt=1)
    ec_threshold_ds_m: float = Field(gt=0)
    ec_slope_pct_per_ds_m: float = Field(ge=0)
    notes: str | None = None


class CropProfileOut(CropProfileIn, ORM):
    id: int


class ZoneIn(BaseModel):
    greenhouse_id: int
    name: str
    crop_profile_id: int | None = None
    planting_date: date | None = None
    area_m2: float = Field(500, gt=0)
    plant_count: int = Field(0, ge=0)
    soil_type: str = "sandy loam"
    field_capacity: float = Field(0.30, gt=0, lt=1)
    wilting_point: float = Field(0.13, gt=0, lt=1)
    wetted_fraction: float = Field(0.6, gt=0, le=1)
    trigger_depletion_pct: float = Field(20.0, ge=5, le=80)
    max_pulse_min: float = Field(60.0, ge=5, le=180)
    emitter_count: int = Field(0, ge=0)
    emitter_flow_lph: float = Field(2.0, ge=0)
    application_efficiency: float = Field(0.9, gt=0, le=1)
    pressure_min_bar: float = Field(0.8, ge=0)
    pressure_max_bar: float = Field(2.5, gt=0)
    automation_mode: AutomationMode = "approval"
    max_daily_volume_l: float | None = Field(None, gt=0)

    @field_validator("wilting_point")
    @classmethod
    def _wp_below_fc(cls, v, info):
        fc = info.data.get("field_capacity")
        if fc is not None and v >= fc:
            raise ValueError("wilting_point must be below field_capacity")
        return v


class ZoneUpdate(BaseModel):
    name: str | None = None
    crop_profile_id: int | None = None
    planting_date: date | None = None
    area_m2: float | None = Field(None, gt=0)
    plant_count: int | None = Field(None, ge=0)
    soil_type: str | None = Field(None, max_length=60)
    field_capacity: float | None = Field(None, gt=0, lt=1)
    wilting_point: float | None = Field(None, gt=0, lt=1)
    wetted_fraction: float | None = Field(None, gt=0, le=1)
    trigger_depletion_pct: float | None = Field(None, ge=5, le=80)
    max_pulse_min: float | None = Field(None, ge=5, le=180)
    emitter_count: int | None = Field(None, ge=0)
    emitter_flow_lph: float | None = Field(None, ge=0)
    application_efficiency: float | None = Field(None, gt=0, le=1)
    pressure_min_bar: float | None = Field(None, ge=0)
    pressure_max_bar: float | None = Field(None, gt=0)
    automation_mode: AutomationMode | None = None
    max_daily_volume_l: float | None = Field(None, gt=0)
    # Growth stage observed in the field; replaces the calendar for Kc and roots. null = calendar.
    stage_override: Stage | None = None


class ZoneOut(ZoneIn, ORM):
    id: int
    stage_override: str | None = None


class PlantIn(BaseModel):
    label: str
    row: int | None = None
    position: int | None = None
    notes: str | None = None


class PlantOut(PlantIn, ORM):
    id: int
    zone_id: int


# ---- devices ---------------------------------------------------------------

class SensorIn(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    device_id: str = Field(min_length=1, max_length=80)
    greenhouse_id: int
    zone_id: int | None = None
    metric: Metric
    depth_cm: float | None = None
    active: bool = True
    position: str | None = Field(None, max_length=120)  # where it sits: row, plant, emitter distance


class SensorOut(SensorIn, ORM):
    id: int
    unit: str
    last_seen_at: UTCDateTime | None
    last_value: float | None
    cal_gain: float | None = None
    cal_offset: float | None = None
    calibrated_at: UTCDateTime | None = None


class ActuatorIn(BaseModel):
    key: str = Field(min_length=1, max_length=80)
    device_id: str = Field(min_length=1, max_length=80)
    zone_id: int | None = None
    kind: Literal["valve", "pump"] = "valve"


class ActuatorOut(ActuatorIn, ORM):
    id: int
    state: str
    state_changed_at: UTCDateTime | None


class ReadingIn(BaseModel):
    sensor: str
    value: float
    time: datetime | None = None


class IngestIn(BaseModel):
    readings: list[ReadingIn] = Field(max_length=5000)


class IngestOut(BaseModel):
    accepted: int
    duplicates: int
    rejected: list[dict]


# ---- irrigation ------------------------------------------------------------

class RecommendationOut(ORM):
    id: int
    zone_id: int
    created_at: UTCDateTime
    should_irrigate: bool
    urgency: str
    volume_l: float
    duration_min: float
    gross_mm: float
    etc_mm: float
    daily_requirement_l: float
    depletion_pct: float
    confidence: str
    details: dict
    status: str
    decided_at: UTCDateTime | None
    decided_by: str | None
    rejection_reason: str | None = None
    feedback: str | None = None
    approved_duration_min: float | None = None


class DecisionIn(BaseModel):
    decided_by: str | None = None
    # Optional farmer adjustment of the recommended duration.
    duration_min: float | None = Field(None, gt=0, le=180)
    # Feedback: why a proposal was rejected or changed. Used to review the engine, never to retrain silently.
    reason: RejectionReason | None = None
    feedback: str | None = Field(None, max_length=1000)


class ManualIrrigationIn(BaseModel):
    duration_min: float = Field(gt=0, le=180)
    note: str | None = None


class IrrigationEventOut(ORM):
    id: int
    zone_id: int
    recommendation_id: int | None
    source: str
    status: str
    requested_at: UTCDateTime
    started_at: UTCDateTime | None
    ended_at: UTCDateTime | None
    planned_duration_min: float
    planned_volume_l: float | None
    actual_volume_l: float | None
    moisture_before: float | None
    moisture_after: float | None
    note: str | None


class ScheduleIn(BaseModel):
    start_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    duration_min: float = Field(gt=0, le=180)
    weekdays: str = Field("0,1,2,3,4,5,6", pattern=r"^[0-6](,[0-6])*$")
    enabled: bool = True


class ScheduleOut(ScheduleIn, ORM):
    id: int
    zone_id: int
    last_run_on: date | None


class AlertOut(ORM):
    id: int
    greenhouse_id: int | None
    zone_id: int | None
    sensor_id: int | None
    kind: str
    severity: str
    message: str
    details: dict
    created_at: UTCDateTime
    last_seen_at: UTCDateTime
    acknowledged_at: UTCDateTime | None
    resolved_at: UTCDateTime | None


class Point(BaseModel):
    t: UTCDateTime
    v: float
    min: float | None = None
    max: float | None = None


# ---- accounts --------------------------------------------------------------

Language = Literal["fr", "ar", "en"]
Role = Literal["owner", "manager", "viewer"]
Severity = Literal["info", "warning", "critical"]
Channel = Literal["sms", "whatsapp"]
PHONE_PATTERN = r"^\+[1-9]\d{7,14}$"  # E.164


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=200)


class FarmAccess(BaseModel):
    id: int
    name: str
    role: str


class UserOut(ORM):
    id: int
    email: str
    name: str
    is_admin: bool
    active: bool
    language: str
    phone: str | None
    notify_channels: list[str]
    notify_min_severity: str
    notify_approvals: bool
    notify_irrigation_done: bool = False
    created_at: UTCDateTime
    last_login_at: UTCDateTime | None


class MeOut(UserOut):
    farms: list[FarmAccess]


class LoginOut(BaseModel):
    token: str
    user: MeOut


class ProfileUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    language: Language | None = None
    phone: str | None = Field(None, pattern=PHONE_PATTERN)
    notify_channels: list[Channel] | None = None
    notify_min_severity: Severity | None = None
    notify_approvals: bool | None = None
    notify_irrigation_done: bool | None = None


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


class MemberIn(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Role = "viewer"
    # Only for a person who has no account yet.
    name: str | None = Field(None, max_length=120)
    password: str | None = Field(None, min_length=10, max_length=200)
    phone: str | None = Field(None, pattern=PHONE_PATTERN)
    language: Language = "fr"


class MemberUpdate(BaseModel):
    role: Role


class MemberOut(BaseModel):
    user_id: int
    email: str
    name: str
    role: str
    phone: str | None
    active: bool


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=10, max_length=200)
    is_admin: bool = False
    language: Language = "fr"
    phone: str | None = Field(None, pattern=PHONE_PATTERN)


class UserAdminUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    is_admin: bool | None = None
    active: bool | None = None
    password: str | None = Field(None, min_length=10, max_length=200)


class DeviceKeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class DeviceKeyOut(ORM):
    id: int
    farm_id: int
    name: str
    prefix: str
    created_at: UTCDateTime
    last_used_at: UTCDateTime | None
    revoked_at: UTCDateTime | None


class DeviceKeyCreated(DeviceKeyOut):
    key: str  # shown once


class NotificationOut(ORM):
    id: int
    topic: str
    channel: str
    to: str
    body: str
    status: str
    attempts: int
    error: str | None
    created_at: UTCDateTime
    sent_at: UTCDateTime | None


# ---- updates of the hierarchy ----------------------------------------------

class FarmUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    region: str | None = None
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    timezone: str | None = None
    water_source: WaterSource | None = None


class GreenhouseUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    area_m2: float | None = Field(None, ge=0)
    cover_type: str | None = None
    et_factor: float | None = Field(None, gt=0, le=1.2)
    water_ec_ds_m: float | None = Field(None, ge=0, le=20)
    air_temp_min_c: float | None = Field(None, ge=-10, le=50)
    air_temp_max_c: float | None = Field(None, ge=0, le=60)


class SensorUpdate(BaseModel):
    zone_id: int | None = None
    depth_cm: float | None = None
    active: bool | None = None
    position: str | None = Field(None, max_length=120)


class ActuatorUpdate(BaseModel):
    zone_id: int | None = None
    device_id: str | None = Field(None, min_length=1, max_length=80)


# ---- crop cycles -----------------------------------------------------------

class CropCycleIn(BaseModel):
    crop_profile_id: int
    variety: str | None = Field(None, max_length=120)
    planted_on: date
    plant_count: int = Field(0, ge=0)
    expected_end_on: date | None = None
    notes: str | None = Field(None, max_length=2000)


class CropCycleClose(BaseModel):
    ended_on: date
    yield_kg: float | None = Field(None, ge=0)
    notes: str | None = Field(None, max_length=2000)


class CropCycleOut(ORM):
    id: int
    zone_id: int
    crop_profile_id: int
    variety: str | None
    planted_on: date
    ended_on: date | None
    plant_count: int
    expected_end_on: date | None
    yield_kg: float | None
    notes: str | None
    created_at: UTCDateTime


# ---- device registry -------------------------------------------------------

class DeviceIn(BaseModel):
    device_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    farm_id: int
    name: str | None = Field(None, max_length=120)
    kind: Literal["controller", "gateway"] = "controller"
    sample_period_s: int = Field(15, ge=1, le=86400)


class DeviceUpdate(BaseModel):
    name: str | None = Field(None, max_length=120)
    kind: Literal["controller", "gateway"] | None = None
    sample_period_s: int | None = Field(None, ge=1, le=86400)


class DeviceOut(ORM):
    id: int
    device_id: str
    farm_id: int
    name: str | None
    kind: str
    sample_period_s: int
    firmware_version: str | None
    last_seen_at: UTCDateTime | None
    last_status_at: UTCDateTime | None
    rssi_dbm: float | None
    supply_v: float | None
    uptime_s: int | None
    buffered: int | None
    created_at: UTCDateTime
    online: bool = False
    sensors: int = 0
    actuators: int = 0


class CalibrationPoint(BaseModel):
    raw: float
    reference: float


class CalibrationIn(BaseModel):
    method: Literal["offset", "linear", "two_point", "reset"]
    gain: float | None = Field(None, gt=0, le=100)
    offset: float | None = Field(None, ge=-1000, le=1000)
    points: list[CalibrationPoint] = Field(default_factory=list, max_length=20)
    notes: str | None = Field(None, max_length=1000)


class CalibrationOut(ORM):
    id: int
    sensor_id: int
    created_at: UTCDateTime
    method: str
    gain: float
    offset: float
    points: list
    notes: str | None
    created_by: str | None


# ---- SaaS: organizations, plans, subscriptions, audit ----------------------

class PlanIn(BaseModel):
    code: str = Field(min_length=1, max_length=40, pattern=r"^[a-z0-9_-]+$")
    name: str = Field(min_length=1, max_length=120)
    max_zones: int | None = Field(None, ge=1)
    max_farms: int | None = Field(None, ge=1)
    price_mad_per_zone_season: float | None = Field(None, ge=0)
    features: list[str] = Field(default_factory=list)
    active: bool = True


class PlanOut(PlanIn, ORM):
    id: int


class OrganizationIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    legal_name: str | None = Field(None, max_length=200)
    ice: str | None = Field(None, max_length=20)
    contact_email: str | None = Field(None, max_length=255)
    contact_phone: str | None = Field(None, max_length=20)
    status: Literal["active", "suspended"] = "active"


class OrganizationUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=160)
    legal_name: str | None = Field(None, max_length=200)
    ice: str | None = Field(None, max_length=20)
    contact_email: str | None = Field(None, max_length=255)
    contact_phone: str | None = Field(None, max_length=20)
    status: Literal["active", "suspended"] | None = None


class OrganizationOut(OrganizationIn, ORM):
    id: int
    created_at: UTCDateTime


class SubscriptionIn(BaseModel):
    plan_id: int
    starts_on: date
    ends_on: date | None = None
    zones_billed: int = Field(0, ge=0)
    status: Literal["trial", "active", "past_due", "cancelled"] = "active"
    invoice_ref: str | None = Field(None, max_length=80)
    notes: str | None = Field(None, max_length=2000)


class SubscriptionOut(SubscriptionIn, ORM):
    id: int
    organization_id: int
    created_at: UTCDateTime
    plan: PlanOut


class AuditOut(ORM):
    id: int
    at: UTCDateTime
    farm_id: int | None
    user_id: int | None
    actor: str
    action: str
    object_type: str | None
    object_id: int | None
    details: dict
    ip: str | None
