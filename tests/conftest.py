import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]
directory = TemporaryDirectory(prefix="dinepilot-tests-")
os.environ["DATABASE_URL"] = "sqlite:///" + directory.name + "/tests.db"
os.environ["DEV_RESET_TOKENS"] = "1"

from app.db import Base, engine
from app.main import RATE, app


@pytest.fixture(autouse=True)
def database():
    RATE.clear()
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    with TestClient(app) as browser:
        yield browser
