import cv2
import numpy as np
from fastapi.testclient import TestClient

from app.config import Settings
from app.database.repository import LiveCameraRepository
from app.main import create_app


class FakeDetector:
    def __init__(self, rows): self.rows=rows
    def detect(self, frame, frame_number):
        return [dict(row,frame_number=frame_number) for row in self.rows]


def configure_models(app):
    person=app.state.model_manager.get("person_detector")
    person.model=FakeDetector([{"category":"person","confidence":.9,"bbox":[1,2,20,25]}]);person.ready=True
    fire=app.state.model_manager.get("fire_smoke_detector")
    fire.model=FakeDetector([{"category":"smoke","confidence":.8,"bbox":[3,4,18,22]},
                             {"category":"fire","confidence":.7,"bbox":[22,10,40,30]}]);fire.ready=True


def create_session(client):
    return client.post("/api/live-camera/sessions").json()["session_id"]


def jpeg_frame(width=64,height=48):
    ok,data=cv2.imencode(".jpg",np.full((height,width,3),80,dtype=np.uint8))
    assert ok
    return data.tobytes()


def send_metadata(ws,sequence=1,width=64,height=48,mime="image/jpeg"):
    ws.send_json({"sequence":sequence,"capture_timestamp":"2026-11-25T12:00:00Z",
                  "width":width,"height":height,"mime_type":mime})


def test_live_session_frame_ingestion_detections_and_sqlite_persistence(client):
    configure_models(client.app); session_id=create_session(client); jpeg=jpeg_frame()
    with client.websocket_connect(f"/api/ws/live-camera/{session_id}") as ws:
        send_metadata(ws);ws.send_bytes(jpeg);result=ws.receive_json()
        assert result["type"]=="frame_result" and result["sequence"]==1
        assert {d["category"] for d in result["detections"]}=={"person","fire","smoke"}
        assert all(d["frame_sequence"]==1 and d["frame_timestamp"]=="2026-11-25T12:00:00Z" for d in result["detections"])
        assert all(max(d["bbox"][::2])<=64 and max(d["bbox"][1::2])<=48 for d in result["detections"])
    repo=client.app.state.live_camera_repository
    assert repo.get(session_id)["status"]=="stopped"
    assert repo.get(session_id)["last_sequence"]==1
    assert len(repo.detections(session_id))==3
    response=client.get(f"/api/live-camera/sessions/{session_id}/detections")
    assert response.status_code==200 and len(response.json()["detections"])==3
    recreated=type(repo)(repo.path)
    assert recreated.get(session_id)["detection_count"]==3


def test_live_session_rejects_invalid_jpeg_and_marks_failure(client):
    configure_models(client.app); session_id=create_session(client)
    with client.websocket_connect(f"/api/ws/live-camera/{session_id}") as ws:
        send_metadata(ws);ws.send_bytes(b"not jpeg")
        assert ws.receive_json()["type"]=="error"
    row=client.app.state.live_camera_repository.get(session_id)
    assert row["status"]=="failed" and "invalid jpeg" in row["error"].lower()


def test_live_session_rejects_wrong_dimensions_mime_and_duplicate_sequence(client):
    configure_models(client.app);session_id=create_session(client)
    with client.websocket_connect(f"/api/ws/live-camera/{session_id}") as ws:
        send_metadata(ws,mime="image/png");ws.send_bytes(jpeg_frame())
        assert ws.receive_json()["type"]=="error"
    session_id=create_session(client)
    with client.websocket_connect(f"/api/ws/live-camera/{session_id}") as ws:
        send_metadata(ws,width=32,height=32);ws.send_bytes(jpeg_frame())
        assert ws.receive_json()["type"]=="error"
    session_id=create_session(client)
    with client.websocket_connect(f"/api/ws/live-camera/{session_id}") as ws:
        send_metadata(ws,sequence=1);ws.send_bytes(jpeg_frame());ws.receive_json()
        send_metadata(ws,sequence=1)
        assert ws.receive_json()["type"]=="error"


def test_live_session_creation_reports_missing_models_and_rest_video_api_remains(client):
    response=client.post("/api/live-camera/sessions")
    assert response.status_code==503
    upload=client.post("/api/videos",files={"file":("clip.mp4",b"video","video/mp4")})
    assert upload.status_code==201


def test_live_stop_and_incident_websocket_are_compatible(client):
    configure_models(client.app);sid=create_session(client)
    stopped=client.post(f"/api/live-camera/sessions/{sid}/stop")
    assert stopped.status_code==200 and stopped.json()["status"]=="stopped"
    with client.websocket_connect("/api/ws/events") as ws:
        created=client.post("/api/incidents",json={"category":"smoke","timestamp":"2026-11-25T12:00:00Z",
            "mode":"live","review_status":"pending"})
        assert created.status_code==201
        event=ws.receive_json()
        assert event["type"]=="incident_created" and event["data"]["category"]=="smoke"


def test_startup_recovers_interrupted_live_sessions_and_serves_configured_page(tmp_path):
    db_path=tmp_path/"live.sqlite3"
    repo=LiveCameraRepository(db_path)
    repo.create("interrupted","2026-11-25T12:00:00+00:00")
    config=Settings(database_path=db_path,video_directory=tmp_path/"videos",
        person_model_path=tmp_path/"missing-person.pt",fire_smoke_model_path=tmp_path/"missing-fire.pt",
        live_camera_max_fps=1.5,live_camera_jpeg_quality=68,live_camera_max_dimension=960)
    with TestClient(create_app(config)) as test_client:
        row=test_client.app.state.live_camera_repository.get("interrupted")
        assert row["status"]=="failed"
        assert "server restart" in row["error"].lower()
        page=test_client.get("/api/live-camera").text
        assert "__MAX_FPS__" not in page and "__JPEG_QUALITY__" not in page
        assert "SERVER_MAX_FPS=1.5,MAX_DIMENSION=960" in page
        assert 'value="0.68"' in page
