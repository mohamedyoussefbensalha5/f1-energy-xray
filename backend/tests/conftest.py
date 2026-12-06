import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "src")]
os.chdir(ROOT)  # config/ lookup relative to the repository


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("XRAY_ADMIN_TOKEN", raising=False)
    from app.main import create_app

    app = create_app(database_url=f"sqlite:///{tmp_path / 'test.db'}", seed=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def seeded_client(tmp_path, monkeypatch):
    monkeypatch.delenv("XRAY_ADMIN_TOKEN", raising=False)
    from app.main import create_app

    app = create_app(database_url=f"sqlite:///{tmp_path / 'seed.db'}", seed=True)
    with TestClient(app) as c:
        yield c
