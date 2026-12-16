from datetime import datetime, timezone

import cv2
import numpy as np

from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_hub import EventHub
from app.services.event_verifier import EventVerifier
from app.services.model_manager import ModelManager
from app.services.video_service import VideoService


class MockPersonDetector:
    def detect(self, _frame, frame_number):
        return [{"category": "person", "confidence": 0.875,
                 "bbox": [1.0, 2.0, 10.0, 12.0], "frame_number": frame_number}]


class MockFireSmokeDetector:
    def detect(self, _frame, frame_number):
        return [{"category": "smoke", "confidence": 0.82,
                 "bbox": [3.0, 4.0, 9.0, 10.0], "frame_number": frame_number}]


def ready_model_manager():
    manager = ModelManager()
    manager.register("person_detector", MockPersonDetector)
    manager.register("fire_smoke_detector", MockFireSmokeDetector)
    assert manager.load("person_detector").ready
    assert manager.load("fire_smoke_detector").ready
    return manager


def write_synthetic_video(path, frame_count=3):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    assert writer.isOpened(), "OpenCV test environment must support MP4V writing"
    for frame_number in range(frame_count):
        frame = np.zeros((48, 64, 3), dtype=np.uint8)
        frame[:, :, 1] = frame_number * 20
        writer.write(frame)
    writer.release()
    assert path.is_file() and path.stat().st_size > 0


def make_service(tmp_path, database_path, models=None, verifier=None):
    repository = VideoSessionRepository(database_path)
    incidents = IncidentRepository(database_path)
    service = VideoService(tmp_path / "videos", EventHub(), models or ModelManager(),
                           repository, incidents, verifier or EventVerifier())
    return service, repository


def test_completed_job_and_frame_detections_survive_service_recreation(tmp_path, database_path):
    source = tmp_path / "synthetic.mp4"
    write_synthetic_video(source)
    service, repository = make_service(tmp_path, database_path, ready_model_manager())

    created = service.create_session(source, source_filename="synthetic-source.mp4")
    service.process(created["session_id"])

    completed = repository.get(created["session_id"])
    assert completed["status"] == "completed"
    assert completed["frames_processed"] == 3
    assert completed["total_frames"] == 3
    assert completed["person_detection_count"] == 3
    assert completed["smoke_detection_count"] == 3
    assert completed["source_filename"] == "synthetic-source.mp4"
    frame_timestamps = {row["frame_number"]: row
                        for row in repository.frame_timestamps(created["session_id"])}
    assert completed["detections"] == [
        detection
        for frame_number in (1, 2, 3)
        for detection in (
            {"category": "person", "confidence": 0.875,
             "bbox": [1.0, 2.0, 10.0, 12.0], "frame_number": frame_number,
                 "timestamp_seconds": frame_timestamps[frame_number]["timestamp_seconds"],
                 "timestamp_source": frame_timestamps[frame_number]["timestamp_source"],
                 "timestamp_status": frame_timestamps[frame_number]["timestamp_status"],
                 "timestamp_value_text": frame_timestamps[frame_number]["timestamp_value_text"],
                 "coordinate_space": "original_decoded_frame_pixels"},
            {"category": "smoke", "confidence": 0.82,
             "bbox": [3.0, 4.0, 9.0, 10.0], "frame_number": frame_number,
                 "timestamp_seconds": frame_timestamps[frame_number]["timestamp_seconds"],
                 "timestamp_source": frame_timestamps[frame_number]["timestamp_source"],
                 "timestamp_status": frame_timestamps[frame_number]["timestamp_status"],
                 "timestamp_value_text": frame_timestamps[frame_number]["timestamp_value_text"],
                 "coordinate_space": "original_decoded_frame_pixels"},
        )
    ]
    assert completed["last_detections"] == completed["detections"][-2:]

    # A new service and repository instance read the persisted job rather than process memory.
    recreated_service, recreated_repository = make_service(tmp_path, database_path)
    recovered = recreated_service.get(created["session_id"])
    assert recovered == recreated_repository.get(created["session_id"])
    assert recovered["status"] == "completed"
    assert recovered["detections"] == completed["detections"]
    assert recovered["detections"][2]["frame_number"] == 2
    assert recovered["detections"][2]["bbox"] == [1.0, 2.0, 10.0, 12.0]


def test_video_processing_verifies_repeated_mock_detections_after_persisting_raw_rows(tmp_path, database_path):
    source = tmp_path / "synthetic-for-verification.mp4"
    write_synthetic_video(source)
    service, repository = make_service(
        tmp_path, database_path, ready_model_manager(), EventVerifier(min_support_frames=3, window_frames=30)
    )
    session = service.create_session(source)

    service.process(session["session_id"])

    raw = repository.detection_records(session["session_id"])
    incidents = service.incidents.list()
    assert len(raw) == 6
    assert {row["category"] for row in incidents} == {"person", "smoke"}
    for incident in incidents:
        linked = service.incidents.supporting_detection_ids(incident["incident_id"])
        assert len(linked) == 3
        assert all(any(detection["detection_id"] == item for detection in raw) for item in linked)


def test_failed_and_stopped_states_survive_service_recreation(tmp_path, database_path, monkeypatch):
    class ClosedCapture:
        def isOpened(self):
            return False

        def release(self):
            pass

    monkeypatch.setattr("app.services.video_service.cv2.VideoCapture", lambda _path: ClosedCapture())
    service, repository = make_service(tmp_path, database_path, ready_model_manager())
    source = tmp_path / "unreadable.mp4"
    source.write_bytes(b"not a video")

    failed = service.create_session(source)
    service.process(failed["session_id"])
    assert repository.get(failed["session_id"])["status"] == "failed"
    assert "could not open" in repository.get(failed["session_id"])["error"].lower()

    stopped = service.create_session(source)
    stopped_response = service.stop(stopped["session_id"])
    assert stopped_response["status"] == "stopped"

    recreated_service, _ = make_service(tmp_path, database_path)
    assert recreated_service.get(failed["session_id"])["status"] == "failed"
    assert recreated_service.get(stopped["session_id"])["status"] == "stopped"


def test_session_schema_initialization_preserves_existing_incidents(tmp_path, database_path):
    incidents = IncidentRepository(database_path)
    existing = incidents.create({
        "category": "manual_review",
        "confidence": None,
        "timestamp": datetime.now(timezone.utc),
        "session_id": "prior-session",
        "evidence_reference": None,
        "review_status": "pending",
        "mode": "simulation",
    })

    VideoSessionRepository(database_path)

    rows = incidents.list()
    assert len(rows) == 1
    assert rows[0]["incident_id"] == existing["incident_id"]
    assert incidents.update_status(existing["incident_id"], "reviewed")["review_status"] == "reviewed"
