import os
import csv
from pathlib import Path

import cv2
import numpy as np
import pytest

from app.config import settings
from app.main import resolve_project_path
from app.services.fire_smoke_detector import FireSmokeDetector


class MockBoxes:
    cls = np.array([1, 0, 2], dtype=np.float32)
    conf = np.array([0.94, 0.83, 0.99], dtype=np.float32)
    xyxy = np.array([[10, 12, 50, 62], [4, 6, 44, 46], [0, 0, 20, 20]], dtype=np.float32)


class MockResult:
    boxes = MockBoxes()


def test_model_class_names_are_mapped_from_loaded_names_not_assumed_ids(tmp_path, monkeypatch):
    weights = tmp_path / "fire_smoke.pt"
    weights.write_bytes(b"unit-test-weights")

    class Model:
        task = "detect"
        names = {7: "Fire", 3: "Smoke", 4: "person"}

    monkeypatch.setattr(FireSmokeDetector, "_load_model", staticmethod(lambda _path: Model()))
    detector = FireSmokeDetector.load(weights)

    assert detector.class_ids == {"fire": 7, "smoke": 3, "person": 4}


def test_detection_parser_returns_only_mapped_fire_and_smoke_classes():
    detections = FireSmokeDetector.parse_results(
        [MockResult()], frame_number=17, class_ids={"fire": 1, "smoke": 0}
    )

    assert detections == [
        {"category": "fire", "confidence": 0.94, "bbox": [10.0, 12.0, 50.0, 62.0], "frame_number": 17},
        {"category": "smoke", "confidence": 0.83, "bbox": [4.0, 6.0, 44.0, 46.0], "frame_number": 17},
    ]


def test_missing_fire_smoke_weights_raise_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="fire/smoke weights are missing"):
        FireSmokeDetector.load(tmp_path / "missing.pt")


def test_model_without_required_label_is_rejected_at_load(tmp_path, monkeypatch):
    weights = tmp_path / "wrong-labels.pt"
    weights.write_bytes(b"unit-test-weights")

    class PersonOnlyModel:
        task = "detect"
        names = {0: "person"}

    monkeypatch.setattr(FireSmokeDetector, "_load_model", staticmethod(lambda _path: PersonOnlyModel()))
    with pytest.raises(RuntimeError, match="do not contain required classes"):
        FireSmokeDetector.load(weights)


def test_fire_smoke_actual_checkpoint_runs_on_positive_and_negative_videos():
    """Opt-in CPU integration; tests inference structure, not two-clip accuracy."""
    weights = resolve_project_path(settings.fire_smoke_model_path)
    positive_path = os.getenv("FIRE_SMOKE_SMOKE_TEST_VIDEO")
    manifest = Path(__file__).resolve().parents[1] / "data" / "fire_smoke_eval" / "manifest.csv"
    if not weights.is_file() or not positive_path or not Path(positive_path).is_file() or not manifest.is_file():
        pytest.skip(
            "Set the existing FIRE_SMOKE_SMOKE_TEST_VIDEO to a positive clip and provide the configured "
            "checkpoint plus data/fire_smoke_eval/manifest.csv"
        )

    negative_path = None
    with manifest.open("r", encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            if row.get("fire_present") == "false" and row.get("smoke_present") == "false":
                candidate = Path(row.get("video_path", ""))
                if candidate.is_file():
                    negative_path = candidate
                    break
    if negative_path is None:
        pytest.skip("The existing evaluation manifest has no available fire/smoke-negative clip")

    detector = FireSmokeDetector.load(
        weights,
        input_size=settings.person_model_input_size,
        confidence_threshold=settings.fire_smoke_confidence_threshold,
    )
    results_by_clip = {}
    for clip_name, video_path in (("positive", Path(positive_path)), ("negative", negative_path)):
        capture = cv2.VideoCapture(str(video_path))
        assert capture.isOpened(), f"Could not open integration clip: {video_path}"
        frame_number = 0
        sampled_frames = 0
        detections = []
        try:
            while True:
                ok, frame = capture.read()
                if not ok:
                    break
                frame_number += 1
                if (frame_number - 1) % 5:
                    continue
                sampled_frames += 1
                detections.extend(detector.detect(frame, frame_number=frame_number))
        finally:
            capture.release()
        assert frame_number > 0, f"Integration clip had no decodable frames: {video_path}"
        assert all(item["category"] in {"fire", "smoke"} for item in detections)
        assert all(item["frame_number"] % 5 == 1 for item in detections)
        assert all(len(item["bbox"]) == 4 and 0 <= item["confidence"] <= 1 for item in detections)
        results_by_clip[clip_name] = {
            "path": str(video_path), "sampled_frames": sampled_frames, "detections": detections,
        }

    print(f"Real checkpoint: {weights}")
    print(f"Confidence threshold: {detector.confidence_threshold}; sampling: frame 1 then every 5 frames")
    for clip_name, result in results_by_clip.items():
        counts = {category: sum(item["category"] == category for item in result["detections"])
                  for category in ("fire", "smoke")}
        print(f"{clip_name} clip {result['path']}: sampled={result['sampled_frames']}, detections={counts}")
        for item in result["detections"]:
            print(f"  frame={item['frame_number']} category={item['category']} "
                  f"confidence={item['confidence']:.6f} bbox={item['bbox']}")
