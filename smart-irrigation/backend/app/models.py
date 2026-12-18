"""Database model: Farm → Greenhouse → Irrigation zone → Plants, plus IoT and irrigation data."""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow


class Plan(Base):
    """A commercial plan: what a customer may use and its price (set by the platform staff)."""

    __tablename__ = "plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    max_zones: Mapped[int | None] = mapped_column(Integer)  # None = unlimited
    max_farms: Mapped[int | None] = mapped_column(Integer)
    price_mad_per_zone_season: Mapped[float | None] = mapped_column(Float)
    features: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Organization(Base):
    """A customer (tenant): owns one or more farms and holds the subscription."""

    __tablename__ = "organizations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    legal_name: Mapped[str | None] = mapped_column(String(200))
    ice: Mapped[str | None] = mapped_column(String(20))  # Moroccan company identifier
    contact_email: Mapped[str | None] = mapped_column(String(255))
    contact_phone: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), default="active")  # active | suspended
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    farms: Mapped[list[Farm]] = relationship(back_populates="organization")
    subscriptions: Mapped[list[Subscription]] = relationship(back_populates="organization", cascade="all, delete-orphan")


class Subscription(Base):
    __tablename__ = "subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int] = mapped_column(ForeignKey("organizations.id", ondelete="CASCADE"), index=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"))
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    zones_billed: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")  # trial | active | past_due | cancelled
    invoice_ref: Mapped[str | None] = mapped_column(String(80))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="subscriptions")
    plan: Mapped[Plan] = relationship()


class Farm(Base):
    __tablename__ = "farms"
    id: Mapped[int] = mapped_column(primary_key=True)
    organization_id: Mapped[int | None] = mapped_column(ForeignKey("organizations.id", ondelete="SET NULL"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[float] = mapped_column(Float, default=31.63)  # Marrakech
    longitude: Mapped[float] = mapped_column(Float, default=-8.0)
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Casablanca")
    water_source: Mapped[str | None] = mapped_column(String(40))  # well | network | basin | mixed
    # Emergency stop: while set, schedules and automatic mode are paused for the whole farm.
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paused_by: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    organization: Mapped[Organization | None] = relationship(back_populates="farms")

    greenhouses: Mapped[list[Greenhouse]] = relationship(back_populates="farm", cascade="all, delete-orphan")


class Greenhouse(Base):
    __tablename__ = "greenhouses"
    id: Mapped[int] = mapped_column(primary_key=True)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    area_m2: Mapped[float] = mapped_column(Float, default=0)
    cover_type: Mapped[str] = mapped_column(String(60), default="polyethylene")
    # Indoor/outdoor ET ratio (radiation transmission + reduced wind), calibrated per greenhouse.
    et_factor: Mapped[float] = mapped_column(Float, default=0.7)
    # EC of the irrigation water feeding this greenhouse (well / dam / desalination).
    water_ec_ds_m: Mapped[float | None] = mapped_column(Float, default=None)
    # Air temperature band for alerts, entered by the agronomist for the crop grown (no default).
    air_temp_min_c: Mapped[float | None] = mapped_column(Float)
    air_temp_max_c: Mapped[float | None] = mapped_column(Float)

    farm: Mapped[Farm] = relationship(back_populates="greenhouses")
    zones: Mapped[list[Zone]] = relationship(back_populates="greenhouse", cascade="all, delete-orphan")


class CropProfile(Base):
    """Agronomic parameters of a crop variety (Kc curve, roots, salinity tolerance)."""

    __tablename__ = "crop_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    crop: Mapped[str] = mapped_column(String(60))  # tomato, cucumber, pepper…
    variety: Mapped[str] = mapped_column(String(120), default="generic")
    kc_ini: Mapped[float] = mapped_column(Float)
    kc_mid: Mapped[float] = mapped_column(Float)
    kc_end: Mapped[float] = mapped_column(Float)
    stage_ini_days: Mapped[int] = mapped_column(Integer)
    stage_dev_days: Mapped[int] = mapped_column(Integer)
    stage_mid_days: Mapped[int] = mapped_column(Integer)
    stage_late_days: Mapped[int] = mapped_column(Integer)
    root_depth_min_m: Mapped[float] = mapped_column(Float)
    root_depth_max_m: Mapped[float] = mapped_column(Float)
    depletion_fraction: Mapped[float] = mapped_column(Float)
    ec_threshold_ds_m: Mapped[float] = mapped_column(Float)
    ec_slope_pct_per_ds_m: Mapped[float] = mapped_column(Float)
    notes: Mapped[str | None] = mapped_column(Text)


class Zone(Base):
    """An irrigation zone: the area served by one valve."""

    __tablename__ = "zones"
    id: Mapped[int] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouses.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    crop_profile_id: Mapped[int | None] = mapped_column(ForeignKey("crop_profiles.id"))
    planting_date: Mapped[date | None] = mapped_column(Date)
    area_m2: Mapped[float] = mapped_column(Float, default=500)
    plant_count: Mapped[int] = mapped_column(Integer, default=0)
    # Soil hydraulic properties (volumetric fractions)
    soil_type: Mapped[str] = mapped_column(String(60), default="sandy loam")
    field_capacity: Mapped[float] = mapped_column(Float, default=0.30)
    wilting_point: Mapped[float] = mapped_column(Float, default=0.13)
    # Drip system
    wetted_fraction: Mapped[float] = mapped_column(Float, default=0.6)
    # Irrigate when this % of the total available water has been used (capped at the stress threshold).
    trigger_depletion_pct: Mapped[float] = mapped_column(Float, default=20.0)
    max_pulse_min: Mapped[float] = mapped_column(Float, default=60.0)
    emitter_count: Mapped[int] = mapped_column(Integer, default=0)
    emitter_flow_lph: Mapped[float] = mapped_column(Float, default=2.0)
    application_efficiency: Mapped[float] = mapped_column(Float, default=0.9)
    pressure_min_bar: Mapped[float] = mapped_column(Float, default=0.8)
    pressure_max_bar: Mapped[float] = mapped_column(Float, default=2.5)
    # Automation: manual (recommendations only) | approval (farmer approves, then runs) | auto
    automation_mode: Mapped[str] = mapped_column(String(20), default="approval")
    max_daily_volume_l: Mapped[float | None] = mapped_column(Float)
    # Growth stage set by hand when the calendar does not match the crop (initial | development | mid_season | late_season).
    stage_override: Mapped[str | None] = mapped_column(String(20))

    greenhouse: Mapped[Greenhouse] = relationship(back_populates="zones")
    crop_profile: Mapped[CropProfile | None] = relationship()
    plants: Mapped[list[Plant]] = relationship(back_populates="zone", cascade="all, delete-orphan")
    sensors: Mapped[list[Sensor]] = relationship(back_populates="zone")
    actuators: Mapped[list[Actuator]] = relationship(back_populates="zone")


class CropCycle(Base):
    """One season of one crop in one zone: planting to uprooting. The open cycle drives the zone."""

    __tablename__ = "crop_cycles"
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    crop_profile_id: Mapped[int] = mapped_column(ForeignKey("crop_profiles.id"))
    variety: Mapped[str | None] = mapped_column(String(120))
    planted_on: Mapped[date] = mapped_column(Date)
    ended_on: Mapped[date | None] = mapped_column(Date)
    plant_count: Mapped[int] = mapped_column(Integer, default=0)
    expected_end_on: Mapped[date | None] = mapped_column(Date)
    yield_kg: Mapped[float | None] = mapped_column(Float)  # entered at the end of the cycle
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    crop_profile: Mapped[CropProfile] = relationship()


class Plant(Base):
    """Individually tracked (monitored) plants within a zone."""

    __tablename__ = "plants"
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(60))
    row: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)

    zone: Mapped[Zone] = relationship(back_populates="plants")


class Sensor(Base):
    __tablename__ = "sensors"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True)  # identifier used by the device
    device_id: Mapped[str] = mapped_column(String(80), index=True)  # ESP32 / PLC id
    greenhouse_id: Mapped[int] = mapped_column(ForeignKey("greenhouses.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), index=True)
    metric: Mapped[str] = mapped_column(String(40))
    unit: Mapped[str] = mapped_column(String(16))
    depth_cm: Mapped[float | None] = mapped_column(Float)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_value: Mapped[float | None] = mapped_column(Float)
    # Where the probe sits in the zone (e.g. "row 3, 10 cm from emitter").
    position: Mapped[str | None] = mapped_column(String(120))
    # Current calibration: value = gain × raw + offset (history in sensor_calibrations).
    cal_gain: Mapped[float | None] = mapped_column(Float)
    cal_offset: Mapped[float | None] = mapped_column(Float)
    calibrated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    zone: Mapped[Zone | None] = relationship(back_populates="sensors")


class SensorCalibration(Base):
    __tablename__ = "sensor_calibrations"
    id: Mapped[int] = mapped_column(primary_key=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    method: Mapped[str] = mapped_column(String(20))  # offset | linear | two_point | reset
    gain: Mapped[float] = mapped_column(Float, default=1.0)
    offset: Mapped[float] = mapped_column(Float, default=0.0)
    points: Mapped[list] = mapped_column(JSON, default=list)  # [{"raw": .., "reference": ..}, ...]
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[str | None] = mapped_column(String(255))


class Device(Base):
    """A field controller or gateway, registered on one farm."""

    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(80), unique=True)  # id used in MQTT topics
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str | None] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="controller")  # controller | gateway
    sample_period_s: Mapped[int] = mapped_column(Integer, default=15)  # expected time between readings
    firmware_version: Mapped[str | None] = mapped_column(String(40))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rssi_dbm: Mapped[float | None] = mapped_column(Float)
    supply_v: Mapped[float | None] = mapped_column(Float)
    uptime_s: Mapped[int | None] = mapped_column(Integer)
    buffered: Mapped[int | None] = mapped_column(Integer)  # readings waiting on the device
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IngestRejection(Base):
    """Readings refused at ingestion, kept for the data-quality report."""

    __tablename__ = "ingest_rejections"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    farm_id: Mapped[int | None] = mapped_column(Integer, index=True)
    sensor_id: Mapped[int | None] = mapped_column(Integer, index=True)
    sensor_key: Mapped[str] = mapped_column(String(80))
    value: Mapped[str | None] = mapped_column(String(40))
    reason: Mapped[str] = mapped_column(String(200))


class Measurement(Base):
    """Time-series readings; a TimescaleDB hypertable on PostgreSQL."""

    __tablename__ = "measurements"
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    sensor_id: Mapped[int] = mapped_column(ForeignKey("sensors.id", ondelete="CASCADE"), primary_key=True)
    zone_id: Mapped[int | None] = mapped_column(Integer)
    greenhouse_id: Mapped[int] = mapped_column(Integer)
    metric: Mapped[str] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Float)  # calibrated value
    raw_value: Mapped[float | None] = mapped_column(Float)  # as sent by the device, when a calibration applies

    __table_args__ = (
        Index("ix_measurements_zone_metric_time", "zone_id", "metric", "time"),
        Index("ix_measurements_gh_metric_time", "greenhouse_id", "metric", "time"),
    )


class Actuator(Base):
    """Valve, pump or relay driven by a controller."""

    __tablename__ = "actuators"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), unique=True)
    device_id: Mapped[str] = mapped_column(String(80), index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="valve")  # valve | pump
    state: Mapped[str] = mapped_column(String(20), default="closed")  # open | closed | unknown
    state_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    zone: Mapped[Zone | None] = relationship(back_populates="actuators")


class Recommendation(Base):
    __tablename__ = "recommendations"
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    should_irrigate: Mapped[bool] = mapped_column(Boolean)
    urgency: Mapped[str] = mapped_column(String(20))
    volume_l: Mapped[float] = mapped_column(Float)
    duration_min: Mapped[float] = mapped_column(Float)
    gross_mm: Mapped[float] = mapped_column(Float)
    etc_mm: Mapped[float] = mapped_column(Float)
    daily_requirement_l: Mapped[float] = mapped_column(Float)
    depletion_pct: Mapped[float] = mapped_column(Float)
    confidence: Mapped[str] = mapped_column(String(10))
    details: Mapped[dict] = mapped_column(JSON)  # full engine output: reasons, warnings, intermediate values
    # pending | approved | rejected | executed | superseded | info (nothing to do)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[str | None] = mapped_column(String(80))
    # Farmer feedback when rejecting or changing a proposal.
    rejection_reason: Mapped[str | None] = mapped_column(String(40))
    feedback: Mapped[str | None] = mapped_column(Text)
    approved_duration_min: Mapped[float | None] = mapped_column(Float)


class IrrigationEvent(Base):
    __tablename__ = "irrigation_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    recommendation_id: Mapped[int | None] = mapped_column(ForeignKey("recommendations.id", ondelete="SET NULL"))
    source: Mapped[str] = mapped_column(String(20))  # recommendation | manual | schedule | auto
    status: Mapped[str] = mapped_column(String(20), default="requested")  # requested | running | completed | failed | cancelled
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_duration_min: Mapped[float] = mapped_column(Float)
    planned_volume_l: Mapped[float | None] = mapped_column(Float)
    actual_volume_l: Mapped[float | None] = mapped_column(Float)
    moisture_before: Mapped[float | None] = mapped_column(Float)
    moisture_after: Mapped[float | None] = mapped_column(Float)
    note: Mapped[str | None] = mapped_column(Text)


class Schedule(Base):
    """Fixed irrigation schedule, used as a fallback or alongside recommendations."""

    __tablename__ = "schedules"
    id: Mapped[int] = mapped_column(primary_key=True)
    zone_id: Mapped[int] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    start_time: Mapped[str] = mapped_column(String(5))  # "HH:MM" local farm time
    duration_min: Mapped[float] = mapped_column(Float)
    weekdays: Mapped[str] = mapped_column(String(13), default="0,1,2,3,4,5,6")  # Monday = 0
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_on: Mapped[date | None] = mapped_column(Date)


class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    greenhouse_id: Mapped[int | None] = mapped_column(ForeignKey("greenhouses.id", ondelete="CASCADE"), index=True)
    zone_id: Mapped[int | None] = mapped_column(ForeignKey("zones.id", ondelete="CASCADE"), index=True)
    sensor_id: Mapped[int | None] = mapped_column(ForeignKey("sensors.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10))
    message: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceCommand(Base):
    """Outbox of commands sent to controllers (audit trail + delivery to HTTP-polling devices)."""

    __tablename__ = "device_commands"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(80), index=True)
    actuator_key: Mapped[str] = mapped_column(String(80))
    topic: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_via: Mapped[str | None] = mapped_column(String(10))  # mqtt | http


# ---- accounts, access and notifications ------------------------------------

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)  # stored lower-case
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(String(255))
    # Platform staff (installers, agronomists): see and manage every farm.
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    language: Mapped[str] = mapped_column(String(5), default="fr")  # fr | ar | en
    phone: Mapped[str | None] = mapped_column(String(20))  # E.164, e.g. +212612345678
    # Channels used for alerts: subset of ["sms", "whatsapp"].
    notify_channels: Mapped[list] = mapped_column(JSON, default=list)
    notify_min_severity: Mapped[str] = mapped_column(String(10), default="critical")  # info | warning | critical
    # Also message the user when an irrigation waits for approval.
    notify_approvals: Mapped[bool] = mapped_column(Boolean, default=False)
    # Also message the user when an irrigation finishes (volume applied).
    notify_irrigation_done: Mapped[bool] = mapped_column(Boolean, default=False)
    # Incremented on password change or "log out everywhere": invalidates issued tokens.
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    memberships: Mapped[list[FarmMember]] = relationship(back_populates="user", cascade="all, delete-orphan")


class FarmMember(Base):
    """Access of a user to a farm. owner: everything incl. team; manager: operate and configure; viewer: read."""

    __tablename__ = "farm_members"
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True)
    role: Mapped[str] = mapped_column(String(10), default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    user: Mapped[User] = relationship(back_populates="memberships")
    farm: Mapped[Farm] = relationship()


class DeviceKey(Base):
    """Credential of a farm's controllers and gateways (HTTP ingestion, valve states, command polling)."""

    __tablename__ = "device_keys"
    id: Mapped[int] = mapped_column(primary_key=True)
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of the key; the key itself is never stored
    prefix: Mapped[str] = mapped_column(String(16))  # first characters, to recognise a key in lists
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Notification(Base):
    """Outbox of SMS / WhatsApp messages, sent by the worker."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    alert_id: Mapped[int | None] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"), index=True)
    recommendation_id: Mapped[int | None] = mapped_column(ForeignKey("recommendations.id", ondelete="SET NULL"))
    # What the message is about, to avoid repeats: "alert:12", "approval:zone:3", "test".
    topic: Mapped[str] = mapped_column(String(60), default="", index=True)
    channel: Mapped[str] = mapped_column(String(10))  # sms | whatsapp
    to: Mapped[str] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    # pending | sent | failed | skipped (rate limit)
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text)
    provider_id: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    """Who did what: settings, approvals, commands, team and access changes."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    farm_id: Mapped[int | None] = mapped_column(Integer, index=True)
    user_id: Mapped[int | None] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(255))  # email, "device", "system", "service"
    action: Mapped[str] = mapped_column(String(60))  # e.g. zone.update, irrigation.approve
    object_type: Mapped[str | None] = mapped_column(String(40))
    object_id: Mapped[int | None] = mapped_column(Integer)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))


class WeatherDay(Base):
    """Daily outside weather per farm, observed or forecast (Open-Meteo by default)."""

    __tablename__ = "weather_days"
    farm_id: Mapped[int] = mapped_column(ForeignKey("farms.id", ondelete="CASCADE"), primary_key=True)
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    t_min_c: Mapped[float | None] = mapped_column(Float)
    t_max_c: Mapped[float | None] = mapped_column(Float)
    et0_mm: Mapped[float | None] = mapped_column(Float)  # FAO-56 reference ET outside, from the provider
    radiation_mj_m2: Mapped[float | None] = mapped_column(Float)
    precipitation_mm: Mapped[float | None] = mapped_column(Float)
    is_forecast: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[str] = mapped_column(String(40), default="open-meteo")
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
