import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture
def database_path(tmp_path):
    return tmp_path / "db.sqlite3"


@pytest.fixture
def client(tmp_path, database_path):
    config = Settings(database_path=database_path, video_directory=tmp_path / "videos",
                      person_model_path=tmp_path / "missing-yolov8n.pt",
                      fire_smoke_model_path=tmp_path / "missing-fire-smoke.pt", max_upload_bytes=1024)
    with TestClient(create_app(config)) as test_client:
        yield test_client
