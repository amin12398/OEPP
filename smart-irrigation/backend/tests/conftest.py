import os

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite://")  # e.g. a throwaway PostgreSQL
os.environ.pop("MQTT_HOST", None)
os.environ.pop("API_TOKEN", None)
os.environ["SECRET_KEY"] = "test-secret"
os.environ["ADMIN_EMAIL"] = "admin@test.local"
os.environ["ADMIN_PASSWORD"] = "admin-password-1"
os.environ["DEMO_DEVICE_KEY"] = "dk_test_device_key"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.db import Base, SessionLocal, engine, init_db  # noqa: E402
from app.services import automation, notifications  # noqa: E402

ADMIN = ("admin@test.local", "admin-password-1")
DEVICE_KEY = "dk_test_device_key"


@pytest.fixture()
def db():
    Base.metadata.drop_all(engine)
    init_db()
    automation.set_publisher(automation.OutboxOnlyPublisher())
    for channel in notifications.CHANNELS:
        notifications.set_provider(channel, notifications.ConsoleProvider())
    with SessionLocal() as session:
        yield session


@pytest.fixture()
def seeded(db):
    from app.seed import seed_accounts, seed_demo

    farm = seed_demo(db)
    seed_accounts(db, farm)
    db.commit()
    return db


@pytest.fixture()
def client(seeded):
    """Signed in as the platform administrator (owner of the demo farm)."""
    from app.main import app

    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {login(c, *ADMIN)}"
        yield c


@pytest.fixture()
def anon(seeded):
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def device(seeded):
    from app.main import app

    with TestClient(app) as c:
        c.headers["Authorization"] = f"Bearer {DEVICE_KEY}"
        yield c


def login(c: TestClient, email: str, password: str) -> str:
    r = c.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["token"]
