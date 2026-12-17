from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if url in ("sqlite://", "sqlite:///:memory:"):
            from sqlalchemy.pool import StaticPool

            kwargs["poolclass"] = StaticPool
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _):  # pragma: no cover - trivial
            dbapi_conn.execute("PRAGMA foreign_keys=ON")
    return engine


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    with SessionLocal() as session:
        yield session


def init_db(bind=None) -> None:
    """Create tables; on PostgreSQL with TimescaleDB, turn measurements into a hypertable."""
    from . import models  # noqa: F401  (register mappers)

    bind = bind or engine
    Base.metadata.create_all(bind)
    if bind.dialect.name == "postgresql":
        with bind.begin() as conn:
            has_ts = conn.execute(text("SELECT 1 FROM pg_available_extensions WHERE name='timescaledb'")).first()
            if has_ts:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb"))
                conn.execute(text(
                    "SELECT create_hypertable('measurements', 'time', if_not_exists => TRUE, "
                    "migrate_data => TRUE)"
                ))
                # Raw readings are kept 2 years; compress chunks older than 7 days.
                compressed = conn.execute(text(
                    "SELECT compression_enabled FROM timescaledb_information.hypertables "
                    "WHERE hypertable_name = 'measurements'"
                )).scalar()
                if not compressed:
                    conn.execute(text(
                        "ALTER TABLE measurements SET (timescaledb.compress, "
                        "timescaledb.compress_segmentby = 'sensor_id')"
                    ))
                conn.execute(text("SELECT add_compression_policy('measurements', INTERVAL '7 days', if_not_exists => TRUE)"))
                conn.execute(text("SELECT add_retention_policy('measurements', INTERVAL '730 days', if_not_exists => TRUE)"))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; treat naive datetimes from the database as UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
