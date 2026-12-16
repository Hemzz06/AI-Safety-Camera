from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings, settings
from app.database.repository import VideoSessionRepository
from app.main import create_app


INTERRUPTED_ERROR = "Processing interrupted by server restart"


def make_session(repository, session_id, status="queued"):
    timestamp = "2026-11-23T10:00:00+00:00"
    repository.create({
        "session_id": session_id,
        "source_filename": f"{session_id}.mp4",
        "video_path": f"videos/{session_id}.mp4",
        "status": status,
        "created_at": timestamp,
        "updated_at": timestamp,
        "progress": 0.25,
        "last_detections": [],
    })
    return timestamp


def make_app_config(tmp_path, database_path):
    return Settings(
        database_path=database_path,
        video_directory=tmp_path / "videos",
        person_model_path=tmp_path / "missing-person.pt",
        fire_smoke_model_path=tmp_path / "missing-fire-smoke.pt",
    )


def test_startup_marks_stale_processing_session_failed(tmp_path, database_path):
    repository = VideoSessionRepository(database_path)
    make_session(repository, "stale", status="processing")

    with TestClient(create_app(make_app_config(tmp_path, database_path))):
        recovered = repository.get("stale")

    assert recovered["status"] == "failed"
    assert recovered["error"] == INTERRUPTED_ERROR
    assert recovered["completed_at"] is not None


def test_startup_leaves_terminal_sessions_unchanged(tmp_path, database_path):
    repository = VideoSessionRepository(database_path)
    for session_id, status in (("completed", "completed"), ("failed", "failed"),
                               ("stopped", "stopped")):
        make_session(repository, session_id, status=status)
        repository.set_status(session_id, status, error="existing error",
                              updated_at="2026-11-23T10:05:00+00:00")
    before = {session_id: repository.get(session_id)
              for session_id in ("completed", "failed", "stopped")}

    with TestClient(create_app(make_app_config(tmp_path, database_path))):
        after = {session_id: repository.get(session_id)
                 for session_id in ("completed", "failed", "stopped")}

    assert after == before


def test_recovery_is_idempotent_and_does_not_duplicate_detections(tmp_path, database_path):
    repository = VideoSessionRepository(database_path)
    make_session(repository, "stale", status="processing")
    repository.record_frame(
        "stale", frame_number=1,
        detections=[{"category": "person", "confidence": 0.9,
                     "bbox": [1, 2, 10, 12], "frame_number": 1}],
        progress=0.25, frames_processed=1, person_detection_count=1,
        fire_detection_count=0, smoke_detection_count=0,
        updated_at="2026-11-23T10:01:00+00:00",
    )

    config = make_app_config(tmp_path, database_path)
    with TestClient(create_app(config)):
        first = repository.get("stale")
    with TestClient(create_app(config)):
        second = repository.get("stale")

    assert second == first
    assert second["status"] == "failed"
    assert len(second["detections"]) == 1


def test_startup_uses_temporary_database_not_configured_database(tmp_path, database_path):
    configured_database = Path(settings.database_path)
    if not configured_database.is_absolute():
        configured_database = Path.cwd() / configured_database
    assert database_path.resolve() != configured_database.resolve()

    repository = VideoSessionRepository(database_path)
    make_session(repository, "temporary-stale", status="processing")
    config = make_app_config(tmp_path, database_path)
    with TestClient(create_app(config)) as client:
        assert client.app.state.video_sessions.path.resolve() == database_path.resolve()
        assert client.app.state.video_sessions.get("temporary-stale")["status"] == "failed"
