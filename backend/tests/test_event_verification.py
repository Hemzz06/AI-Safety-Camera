from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.config import Settings
from app.database.repository import IncidentRepository, VideoSessionRepository
from app.main import create_app
from app.services.event_verifier import EventVerifier


def create_session(repository, session_id="session-1", status="completed"):
    timestamp = datetime.now(timezone.utc).isoformat()
    repository.create({
        "session_id": session_id,
        "source_filename": f"{session_id}.mp4",
        "video_path": f"videos/{session_id}.mp4",
        "status": status,
        "created_at": timestamp,
        "updated_at": timestamp,
        "progress": 1.0 if status == "completed" else 0.0,
        "last_detections": [],
    })


def add_detection(repository, session_id, frame_number, category, confidence=0.8):
    counts = {"person": 0, "fire": 0, "smoke": 0}
    counts[category] = 1
    repository.record_frame(
        session_id,
        frame_number=frame_number,
        detections=[{
            "category": category,
            "confidence": confidence,
            "bbox": [1.0, 2.0, 12.0, 14.0],
            "frame_number": frame_number,
        }],
        progress=1.0,
        frames_processed=frame_number,
        person_detection_count=counts["person"],
        fire_detection_count=counts["fire"],
        smoke_detection_count=counts["smoke"],
        updated_at=datetime.now(timezone.utc).isoformat(),
    )


def test_isolated_false_positive_remains_raw_but_creates_no_incident(database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    add_detection(sessions, "session-1", 10, "smoke")
    raw_before = sessions.detection_records("session-1")

    created = EventVerifier(min_support_frames=3, window_frames=30).verify(
        "session-1", raw_before, incidents
    )

    assert created == []
    assert incidents.list() == []
    assert sessions.detection_records("session-1") == raw_before


def test_repeated_detections_outside_one_frame_window_do_not_verify(database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    for frame in (1, 2, 3, 4, 40, 41, 42, 43):
        add_detection(sessions, "session-1", frame, "fire")

    verified = EventVerifier(min_support_frames=5, window_frames=30).verify(
        "session-1", sessions.detection_records("session-1"), incidents
    )

    assert verified == []
    assert incidents.list() == []
    assert len(sessions.detection_records("session-1")) == 8


def test_repeated_detection_frames_create_incident_linked_to_raw_evidence(database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    for frame in (10, 15, 20):
        add_detection(sessions, "session-1", frame, "smoke", confidence=0.7 + frame / 100)

    verified = EventVerifier(min_support_frames=3, window_frames=30).verify(
        "session-1", sessions.detection_records("session-1"), incidents
    )

    assert len(verified) == 1 and verified[0][1] is True
    incident = verified[0][0]
    assert incident["category"] == "smoke"
    assert incident["session_id"] == "session-1"
    assert incident["mode"] == "simulation"
    assert incidents.supporting_detection_ids(incident["incident_id"]) == [1, 2, 3]
    assert len(sessions.detection_records("session-1")) == 3


def test_fire_and_smoke_are_verified_as_separate_categories(database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    for frame in (1, 2, 3):
        add_detection(sessions, "session-1", frame, "fire")
    for frame in (10, 11, 12):
        add_detection(sessions, "session-1", frame, "smoke")

    EventVerifier(min_support_frames=3, window_frames=30).verify(
        "session-1", sessions.detection_records("session-1"), incidents
    )

    assert {row["category"] for row in incidents.list()} == {"fire", "smoke"}
    for incident in incidents.list():
        linked_categories = {
            next(record["category"] for record in sessions.detection_records("session-1")
                 if record["detection_id"] == detection_id)
            for detection_id in incidents.supporting_detection_ids(incident["incident_id"])
        }
        assert linked_categories == {incident["category"]}


def test_verification_is_idempotent_after_repository_and_verifier_recreation(database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    for frame in (5, 6, 7):
        add_detection(sessions, "session-1", frame, "fire")
    raw = sessions.detection_records("session-1")

    first = EventVerifier(3, 30).verify("session-1", raw, incidents)
    second = EventVerifier(3, 30).verify(
        "session-1", VideoSessionRepository(database_path).detection_records("session-1"),
        IncidentRepository(database_path),
    )

    assert len(first) == 1 and first[0][1] is True
    assert len(second) == 1 and second[0][1] is False
    assert len(IncidentRepository(database_path).list()) == 1
    assert IncidentRepository(database_path).supporting_detection_ids(first[0][0]["incident_id"]) == [1, 2, 3]


def test_startup_reconciles_completed_session_once_and_preserves_review_data(tmp_path, database_path):
    sessions = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    create_session(sessions)
    for frame in range(1, 9):
        add_detection(sessions, "session-1", frame, "smoke")
    legacy = incidents.create({
        "category": "manual_review",
        "confidence": None,
        "timestamp": datetime.now(timezone.utc),
        "session_id": None,
        "evidence_reference": None,
        "review_status": "pending",
        "mode": "simulation",
    })
    incidents.update_status(legacy["incident_id"], "reviewed")

    config = Settings(
        database_path=database_path,
        video_directory=tmp_path / "videos",
        person_model_path=tmp_path / "missing-person.pt",
        fire_smoke_model_path=tmp_path / "missing-fire-smoke.pt",
    )
    for _ in range(2):
        with TestClient(create_app(config)):
            pass

    rows = IncidentRepository(database_path).list()
    assert len(rows) == 2
    assert next(row for row in rows if row["incident_id"] == legacy["incident_id"])["review_status"] == "reviewed"
    verified = next(row for row in rows if row["category"] == "smoke")
    assert IncidentRepository(database_path).supporting_detection_ids(verified["incident_id"]) == list(range(1, 9))
    assert len(VideoSessionRepository(database_path).detection_records("session-1")) == 8
