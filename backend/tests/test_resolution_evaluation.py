from pathlib import Path
import uuid

import cv2
import numpy as np

from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import EventVerifier
from app.tools.evaluate_detection_verification import _run_clip
from app.tools.evaluate_fire_smoke import ManifestEntry


class FakeCapture:
    def __init__(self, *_args):
        self.index = 0
        self.values = {
            cv2.CAP_PROP_FRAME_WIDTH: 1280,
            cv2.CAP_PROP_FRAME_HEIGHT: 1280,
            cv2.CAP_PROP_FPS: 25,
            cv2.CAP_PROP_FRAME_COUNT: 2,
            cv2.CAP_PROP_FOURCC: cv2.VideoWriter_fourcc(*"mp4v"),
            cv2.CAP_PROP_POS_MSEC: 0,
        }

    def isOpened(self): return True
    def get(self, prop): return self.values.get(prop, 0)
    def read(self):
        self.index += 1
        if self.index > 2: return False, None
        self.values[cv2.CAP_PROP_POS_MSEC] = (self.index - 1) * 40
        return True, np.zeros((1280, 1280, 3), dtype=np.uint8)
    def release(self): pass


class MockDetector:
    class_ids = {"fire": 1, "smoke": 0}
    confidence_threshold = 0.25

    def detect(self, frame, frame_number):
        return [{"category": "smoke", "confidence": 0.7,
                 "bbox": [100, 100, 200, 200], "frame_number": frame_number}]


def test_offline_tiled_clip_profiles_frames_persists_timestamps_and_writes_example(tmp_path, monkeypatch):
    monkeypatch.setattr("app.tools.evaluate_detection_verification.cv2.VideoCapture", FakeCapture)
    db = tmp_path / "isolated.sqlite3"
    sessions = VideoSessionRepository(db)
    incidents = IncidentRepository(db)
    entry = ManifestEntry(tmp_path / "source.mp4", False, True)
    examples = tmp_path / "examples"

    result = _run_clip(
        entry, 1, 1, MockDetector(), sessions, incidents,
        EventVerifier(min_support_frames=8, window_frames=30),
        inference_mode="tiled", examples_dir=examples,
    )

    assert result["status"] == "complete"
    assert result["video_profile"]["width"] == 1280
    assert result["video_profile"]["height"] == 1280
    assert len(result["frame_timestamps"]) == 2
    assert result["frame_timestamps"][1]["timestamp_seconds"] == 0.04
    assert result["frames_tiled"] == 2
    assert result["tile_count"] == 18
    assert result["raw_detection_count"] == 18
    assert result["annotated_example_path"] is not None
    assert Path(result["annotated_example_path"]).is_file()

    session_id = f"offline-eval-1-{uuid.uuid5(uuid.NAMESPACE_URL, str(entry.video_path))}"
    session = sessions.get(session_id)
    assert session is not None
    assert session["video_profile"]["decoded_frame_count"] == 2
    timestamps = sessions.frame_timestamps(session_id)
    assert [row["frame_number"] for row in timestamps] == [1, 2]
    assert [row["timestamp_seconds"] for row in timestamps] == [0.0, 0.04]
    assert all(d["timestamp_seconds"] in {0.0, 0.04} for d in sessions.detection_records(session_id))
