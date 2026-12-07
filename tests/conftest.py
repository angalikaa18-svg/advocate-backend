import os
import tempfile

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg2://lexmarx:lexmarx_dev@localhost:5432/lexmarx_test")
os.environ["ENVIRONMENT"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789"
os.environ["ENCRYPTION_KEY"] = "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY="
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp()

from sqlalchemy.engine import make_url

_test_db_name = make_url(os.environ["DATABASE_URL"]).database or ""
if not _test_db_name.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against non-test database: {_test_db_name!r} (must end with '_test').")

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import engine
from app import seed
from app.main import app


@pytest.fixture(scope="session", autouse=True)
def database():
    Base.metadata.drop_all(engine)
    engine.dispose()
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE IF EXISTS alembic_version")
    command.upgrade(Config("alembic.ini"), "head")
    seed.run(reset=True)
    yield


@pytest.fixture(scope="session")
def client(database):
    return TestClient(app)


def login(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['accessToken']}"}


@pytest.fixture(scope="session")
def admin(client):
    return login(client, "admin@lexandmarx.in", "ChangeMe@123")


@pytest.fixture(scope="session")
def clerk_headers(client, admin):
    client.post("/api/users", headers=admin, json={"name": "Test Clerk", "email": "tclerk@x.in", "role": "Clerk", "password": "Clerk@9999"})
    return login(client, "tclerk@x.in", "Clerk@9999")
