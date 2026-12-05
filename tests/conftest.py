from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db import Base, get_db
from app.main import app
from app.services.settings_service import ensure_defaults
from app.services.ollama_service import OllamaService


@pytest.fixture(autouse=True)
def clear_model_metadata():
    OllamaService._thinking_cache.clear()
    yield
    OllamaService._thinking_cache.clear()


@pytest.fixture
def database(tmp_path: Path):
    database_path = tmp_path / "test_python_teacher.db"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)

    Base.metadata.create_all(bind=engine)

    with TestingSessionLocal() as db:
        ensure_defaults(db)
    yield TestingSessionLocal
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def client(database, monkeypatch):

    def override_get_db():
        db = database()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    # The real lifespan must never seed or modify the user's database in tests.
    monkeypatch.setattr("app.main.init_db", lambda: None)
    monkeypatch.setattr("app.main.ensure_defaults", lambda: None)

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
