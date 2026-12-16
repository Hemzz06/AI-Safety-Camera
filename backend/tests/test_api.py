from datetime import datetime, timezone

import numpy as np


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_cors_preflight_and_api_requests_for_both_dev_hostnames(client):
    for origin in (
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ):
        preflight = client.options("/api/health", headers={
            "Origin": origin,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "accept",
        })
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == origin

        response = client.get("/api/health", headers={"Origin": origin})
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == origin

    unsupported = client.get("/api/health", headers={"Origin": "http://127.0.0.1:5183"})
    assert unsupported.status_code == 200
    assert "access-control-allow-origin" not in unsupported.headers


def test_person_model_is_reported_unavailable_without_weights(client):
    response = client.get("/api/models")
    assert response.status_code == 200
    model = next(item for item in response.json()["models"] if item["name"] == "person_detector")
    assert model["ready"] is False
    assert "weights are missing" in model["error"]
    load_response = client.post("/api/models/person_detector/load")
    assert load_response.status_code == 503
    assert "weights are missing" in load_response.json()["detail"]["error"]
    fire_smoke = next(item for item in response.json()["models"] if item["name"] == "fire_smoke_detector")
    assert fire_smoke["ready"] is False
    assert "fire/smoke weights are missing" in fire_smoke["error"]


def test_video_session_fails_explicitly_when_person_model_is_unavailable(client, monkeypatch):
    class OpenCapture:
        def isOpened(self): return True
        def get(self, _property): return 1
        def release(self): pass

    monkeypatch.setattr("app.services.video_service.cv2.VideoCapture", lambda _path: OpenCapture())
    uploaded = client.post("/api/videos", files={"file": ("clip.mp4", b"test clip", "video/mp4")}).json()
    started = client.post("/api/sessions", json={"video_id": uploaded["video_id"]}).json()

    status = client.get(f"/api/sessions/{started['session_id']}").json()
    assert status["status"] == "failed"
    assert "person detection model is unavailable" in status["error"].lower()
    assert client.get("/api/incidents").json() == []


def test_video_session_retains_person_detections_per_frame(client, monkeypatch):
    class OpenCapture:
        def __init__(self, _path): self.frames_read = 0
        def isOpened(self): return True
        def get(self, _property): return 2
        def read(self):
            self.frames_read += 1
            if self.frames_read > 2:
                return False, None
            return True, np.zeros((16, 16, 3), dtype=np.uint8)
        def release(self): pass

    class Detector:
        def detect(self, _frame, frame_number):
            return [{"category": "person", "confidence": 0.875, "bbox": [1.0, 2.0, 10.0, 12.0],
                     "frame_number": frame_number}]

    class FireSmokeDetector:
        def detect(self, _frame, frame_number):
            return [
                {"category": "fire", "confidence": 0.91, "bbox": [2.0, 3.0, 8.0, 9.0], "frame_number": frame_number},
                {"category": "smoke", "confidence": 0.82, "bbox": [3.0, 4.0, 9.0, 10.0], "frame_number": frame_number},
            ]

    monkeypatch.setattr("app.services.video_service.cv2.VideoCapture", OpenCapture)
    model_state = client.app.state.model_manager.get("person_detector")
    model_state.model = Detector()
    model_state.ready = True
    fire_smoke_state = client.app.state.model_manager.get("fire_smoke_detector")
    fire_smoke_state.model = FireSmokeDetector()
    fire_smoke_state.ready = True
    published_events = []
    monkeypatch.setattr(client.app.state.events, "publish", published_events.append)
    uploaded = client.post("/api/videos", files={"file": ("clip.mp4", b"test clip", "video/mp4")}).json()
    started = client.post("/api/sessions", json={"video_id": uploaded["video_id"]}).json()

    session = client.get(f"/api/sessions/{started['session_id']}").json()
    assert session["status"] == "completed"
    assert session["person_detection_count"] == 2
    assert session["fire_detection_count"] == 2
    assert session["smoke_detection_count"] == 2
    expected = []
    for frame_number, timestamp_status in ((1, "first"), (2, "duplicate")):
        expected.extend([
            {"category": "person", "confidence": 0.875, "bbox": [1.0, 2.0, 10.0, 12.0],
             "frame_number": frame_number, "timestamp_seconds": 0.002,
             "timestamp_source": "opencv_pos_msec", "timestamp_status": timestamp_status,
             "timestamp_value_text": "0.002", "coordinate_space": "original_decoded_frame_pixels"},
            {"category": "fire", "confidence": 0.91, "bbox": [2.0, 3.0, 8.0, 9.0],
             "frame_number": frame_number, "timestamp_seconds": 0.002,
             "timestamp_source": "opencv_pos_msec", "timestamp_status": timestamp_status,
             "timestamp_value_text": "0.002", "coordinate_space": "original_decoded_frame_pixels"},
            {"category": "smoke", "confidence": 0.82, "bbox": [3.0, 4.0, 9.0, 10.0],
             "frame_number": frame_number, "timestamp_seconds": 0.002,
             "timestamp_source": "opencv_pos_msec", "timestamp_status": timestamp_status,
             "timestamp_value_text": "0.002", "coordinate_space": "original_decoded_frame_pixels"},
        ])
    assert session["detections"] == expected
    profile = client.get(f"/api/sessions/{started['session_id']}/profile")
    assert profile.status_code == 200
    assert profile.json()["video_profile"]["width"] == 16
    assert profile.json()["frame_timestamp_count"] == 2
    progress = next(event for event in published_events if event.type == "processing_progress")
    assert progress.data["person_detections"] == session["detections"][:1]
    assert progress.data["fire_smoke_detections"] == session["detections"][1:3]
    assert client.get("/api/incidents").json() == []


def test_upload_and_session_management(client):
    response = client.post("/api/videos", files={"file": ("clip.mp4", b"video bytes", "video/mp4")})
    assert response.status_code == 201
    video_id = response.json()["video_id"]
    started = client.post("/api/sessions", json={"video_id": video_id})
    assert started.status_code == 202
    session_id = started.json()["session_id"]
    status = client.get(f"/api/sessions/{session_id}")
    assert status.status_code == 200
    assert status.json()["status"] in {"failed", "completed"}
    persisted = client.app.state.video_sessions.get(session_id)
    assert persisted is not None
    assert persisted["status"] == status.json()["status"]
    assert persisted["source_filename"] == f"{video_id}.mp4"
    assert client.post(f"/api/sessions/{session_id}/stop").status_code == 200


def test_invalid_uploads(client):
    assert client.post("/api/videos", files={"file": ("clip.avi", b"x", "video/x-msvideo")}).status_code == 415
    assert client.post("/api/videos", files={"file": ("large.mp4", b"x" * 2048, "video/mp4")}).status_code == 413


def test_incident_create_list_and_review(client):
    payload = {"category": "manual_review", "confidence": None, "timestamp": datetime.now(timezone.utc).isoformat(),
               "session_id": "session-1", "evidence_reference": None, "review_status": "pending", "mode": "simulation"}
    created = client.post("/api/incidents", json=payload)
    assert created.status_code == 201
    incident_id = created.json()["incident_id"]
    assert client.get("/api/incidents").json()[0]["incident_id"] == incident_id
    updated = client.patch(f"/api/incidents/{incident_id}/review", json={"review_status": "reviewed"})
    assert updated.status_code == 200
    assert updated.json()["review_status"] == "reviewed"


def test_unreadable_video_fails_cleanly(client):
    uploaded = client.post("/api/videos", files={"file": ("broken.mp4", b"not a real video", "video/mp4")}).json()
    started = client.post("/api/sessions", json={"video_id": uploaded["video_id"]}).json()
    session = client.get(f"/api/sessions/{started['session_id']}").json()
    assert session["status"] == "failed"
    assert "could not open" in session["error"].lower()
