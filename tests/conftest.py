"""Pytest fixtures providing isolated temporary SQLite databases and FastAPI TestClient."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJ_DIR = Path(__file__).resolve().parent.parent
if str(PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(PROJ_DIR))

from backend.app import app  # noqa: E402
from backend.db import connect, init_db  # noqa: E402


@pytest.fixture()
def isolated_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point PLACEMENT_DB_PATH to a fresh per-test SQLite file inside tmp_path."""
    db_file = tmp_path / "test_placement.db"
    monkeypatch.setenv("PLACEMENT_DB_PATH", str(db_file))
    return db_file


@pytest.fixture()
def client(isolated_db_path: Path):
    """Yield a FastAPI TestClient backed by a seeded temporary SQLite DB."""
    init_db(db_path=isolated_db_path, seed=True)
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def empty_conn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Yield a raw SQLite connection with schema initialized and zero seed rows."""
    db_file = tmp_path / "empty_placement.db"
    monkeypatch.setenv("PLACEMENT_DB_PATH", str(db_file))
    init_db(db_path=db_file, seed=False)
    conn = connect(db_file)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
