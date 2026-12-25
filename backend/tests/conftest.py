import os
import tempfile
from pathlib import Path

# Must be set before the app is imported.
_db = Path(tempfile.mkdtemp()) / "test.db"
# TEST_DATABASE_URL runs the suite on PostgreSQL: point it at an empty throwaway database.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_db}"
os.environ["GEMINI_API_KEY"] = ""  # tests never call the real model
os.environ["MCP_URL"] = ""

import pytest
from fastapi.testclient import TestClient

from app.database import Base, SessionLocal, engine
from app.main import app
from scripts.import_dataset import import_dataset


@pytest.fixture(scope="session", autouse=True)
def dataset():
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        import_dataset(db)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session
