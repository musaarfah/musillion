"""Tests run against the local musillion database (the seeded catalog is part of what they check).
Anything a test creates uses the throwaway edition 'zz' or a 'zz_' prefix and is deleted afterwards."""
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import settings
from app.main import app


@pytest.fixture(scope="session")
def db():
    with psycopg.connect(settings.DATABASE_URL, autocommit=True, row_factory=dict_row) as conn:
        yield conn


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin(monkeypatch):
    monkeypatch.setattr("app.api.deps.ADMIN_TOKEN", "test-token")
    return {"X-Admin-Token": "test-token"}


@pytest.fixture
def zz(db, monkeypatch):
    """A throwaway edition, cleaned up after the test (days, plays and 'zz' questions)."""
    monkeypatch.setitem(settings.EDITIONS, "zz", settings.Edition("zz", "Asia/Karachi", questions_per_day=2))
    yield settings.EDITIONS["zz"]
    db.execute("delete from plays where edition = 'zz'")
    db.execute("delete from days where edition = 'zz'")
    db.execute("delete from questions where prompt like 'zz %'")
    db.execute("delete from categories where slug like 'zz_%'")
    db.execute("delete from entities where name like 'Zz %'")
