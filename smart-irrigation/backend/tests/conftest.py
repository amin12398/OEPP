import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")  # e.g. a throwaway PostgreSQL
os.environ.pop("MQTT_HOST", None)
os.environ.pop("API_TOKEN", None)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.services import automation  # noqa: E402


@pytest.fixture()
def db():
    Base.metadata.drop_all(engine)
    init_db()
    automation.set_publisher(automation.OutboxOnlyPublisher())
    with SessionLocal() as session:
        yield session


@pytest.fixture()
def seeded(db):
    from app.seed import seed_demo

    seed_demo(db)
    db.commit()
    return db


@pytest.fixture()
def client(seeded):
    from app.main import app

    with TestClient(app) as c:
        yield c
