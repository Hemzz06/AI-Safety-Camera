from pathlib import Path

import cv2
import numpy as np


def write_test_video(path: Path, size=(64, 48), frame_count=3):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, size)
    assert writer.isOpened(), "OpenCV test environment must support writing MP4V"
    for _ in range(frame_count):
        writer.write(np.zeros((size[1], size[0], 3), dtype=np.uint8))
    writer.release()
    assert path.is_file() and path.stat().st_size > 0


def completed_session(client, source: Path, detections):
    service = client.app.state.video_service
    session = service.create_session(source)
    stored = service.sessions[session["session_id"]]
    stored["status"] = "completed"
    stored["frames_processed"] = 3
    stored["detections"] = detections
    stored["person_detection_count"] = len(detections)
    return session["session_id"]


def test_annotated_endpoint_draws_distinct_mixed_detection_boxes_and_returns_playable_copy(
    client, tmp_path, monkeypatch
):
    source = tmp_path / "source.mp4"
    write_test_video(source)
    source_bytes = source.read_bytes()
    session_id = completed_session(client, source, [
        {"category": "fire", "confidence": 0.91, "bbox": [5, 6, 30, 35], "frame_number": 1},
        {"category": "person", "confidence": 0.87654, "bbox": [20, 10, 44, 36], "frame_number": 2},
        {"category": "smoke", "confidence": 0.82, "bbox": [1, 1, 10, 10], "frame_number": 3},
    ])

    drawn_boxes = []
    labels = []
    original_rectangle = cv2.rectangle
    original_put_text = cv2.putText

    def record_rectangle(frame, point1, point2, color, thickness):
        drawn_boxes.append((point1, point2, color, thickness))
        return original_rectangle(frame, point1, point2, color, thickness)

    def record_text(frame, text, *args):
        labels.append(text)
        return original_put_text(frame, text, *args)

    monkeypatch.setattr(cv2, "rectangle", record_rectangle)
    monkeypatch.setattr(cv2, "putText", record_text)
    response = client.get(f"/api/sessions/{session_id}/annotated-video")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("video/mp4")
    assert response.headers["x-detection-count"] == "3"
    assert response.headers["x-person-detection-count"] == "1"
    assert response.headers["x-fire-detection-count"] == "1"
    assert response.headers["x-smoke-detection-count"] == "1"
    assert drawn_boxes == [
        ((5, 6), (30, 35), (0, 0, 255), 2),
        ((20, 10), (44, 36), (0, 255, 0), 2),
        ((1, 1), (10, 10), (0, 165, 255), 2),
    ]
    assert labels == ["fire 0.91", "person 0.88", "smoke 0.82"]
    assert source.read_bytes() == source_bytes

    output = client.app.state.video_service.sessions[session_id]["annotated_video_path"]
    assert output and Path(output).is_file() and Path(output) != source
    downloaded = tmp_path / "downloaded_annotated.mp4"
    downloaded.write_bytes(response.content)
    capture = cv2.VideoCapture(str(downloaded))
    assert capture.isOpened()
    frame_count = 0
    while True:
        ok, _frame = capture.read()
        if not ok:
            break
        frame_count += 1
    capture.release()
    assert frame_count == 3


def test_annotated_endpoint_returns_playable_copy_when_there_are_zero_detections(client, tmp_path):
    source = tmp_path / "empty-detections.mp4"
    write_test_video(source)
    session_id = completed_session(client, source, [])

    response = client.get(f"/api/sessions/{session_id}/annotated-video")

    assert response.status_code == 200
    assert response.headers["x-person-detection-count"] == "0"
    assert "No supported detections" in response.headers["x-annotation-note"]
    output = tmp_path / "zero_detections.mp4"
    output.write_bytes(response.content)
    capture = cv2.VideoCapture(str(output))
    assert capture.isOpened()
    ok, _frame = capture.read()
    capture.release()
    assert ok


def test_annotated_endpoint_reports_missing_incomplete_and_source_missing_cases(client, tmp_path):
    assert client.get("/api/sessions/no-such-session/annotated-video").status_code == 404

    service = client.app.state.video_service
    incomplete = service.create_session(tmp_path / "not-created.mp4")
    assert client.get(f"/api/sessions/{incomplete['session_id']}/annotated-video").status_code == 409

    missing_source = service.create_session(tmp_path / "also-missing.mp4")
    service.sessions[missing_source["session_id"]]["status"] = "completed"
    response = client.get(f"/api/sessions/{missing_source['session_id']}/annotated-video")
    assert response.status_code == 404
    assert "Source video is missing" in response.json()["detail"]


def test_invalid_stored_bbox_is_a_clear_client_error(client, tmp_path):
    source = tmp_path / "invalid-box.mp4"
    write_test_video(source)
    session_id = completed_session(client, source, [{
        "category": "person", "confidence": 0.9, "bbox": [30, 30, 10, 10], "frame_number": 1,
    }])

    response = client.get(f"/api/sessions/{session_id}/annotated-video")

    assert response.status_code == 422
    assert "Invalid XYXY bounding box" in response.json()["detail"]
