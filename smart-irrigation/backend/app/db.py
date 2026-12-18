from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timezone

import logging

from sqlalchemy import create_engine, event, inspect, text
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
    add_missing_columns(bind)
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


def add_missing_columns(bind) -> list[str]:
    """Add columns that the models have but an existing database lacks.

    ``create_all`` creates missing tables but never alters existing ones. New columns are
    nullable or have a constant default, so adding them is safe on SQLite and PostgreSQL.
    Renames and type changes are not handled: use a proper migration tool for those.
    """
    log = logging.getLogger(__name__)
    added: list[str] = []
    insp = inspect(bind)
    existing_tables = set(insp.get_table_names())
    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue
        present = {c["name"] for c in insp.get_columns(table.name)}
        for col in table.columns:
            if col.name in present:
                continue
            ddl = f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {col.type.compile(dialect=bind.dialect)}'
            default = col.default.arg if col.default is not None and col.default.is_scalar else None
            if default is not None:
                literal = ("TRUE" if default else "FALSE") if isinstance(default, bool) else (
                    str(default) if isinstance(default, (int, float)) else "'" + str(default).replace("'", "''") + "'"
                )
                if bind.dialect.name == "sqlite" and isinstance(default, bool):
                    literal = "1" if default else "0"
                ddl += f" DEFAULT {literal}"
            try:
                with bind.begin() as conn:
                    conn.execute(text(ddl))
                added.append(f"{table.name}.{col.name}")
            except Exception as e:  # pragma: no cover - logged, start-up continues
                log.error("could not add column %s.%s: %s", table.name, col.name, e)
    if added:
        log.warning("database upgraded, columns added: %s", ", ".join(added))
    return added


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; treat naive datetimes from the database as UTC."""
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
