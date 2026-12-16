from pathlib import Path

import numpy as np
import pytest

from app.config import Settings
from app.main import PROJECT_ROOT, resolve_project_path
from app.services.person_detector import YOLOv8PersonDetector


def test_missing_pretrained_weights_raise_a_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="weights are missing"):
        YOLOv8PersonDetector.load(tmp_path / "not-installed.onnx")


def test_ultralytics_results_parser_keeps_only_person_with_frame_metadata():
    # Mock an Ultralytics Results object to test result parsing, not model inference.
    class Boxes:
        cls = np.array([0, 2, 0], dtype=np.float32)
        conf = np.array([0.91, 0.99, 0.72], dtype=np.float32)
        xyxy = np.array([[10.2, 20.7, 80.8, 140.9], [1, 2, 3, 4], [100, 120, 150, 250]], dtype=np.float32)

    class Result:
        boxes = Boxes()

    detections = YOLOv8PersonDetector.parse_results([Result()], frame_number=12, person_class_id=0)

    assert detections == [
        {"category": "person", "confidence": 0.91, "bbox": [10.2, 20.7, 80.8, 140.9], "frame_number": 12},
        {"category": "person", "confidence": 0.72, "bbox": [100.0, 120.0, 150.0, 250.0], "frame_number": 12},
    ]


def test_corrupt_weights_are_reported_as_unavailable(tmp_path, monkeypatch):
    checkpoint = tmp_path / "corrupt.pt"
    checkpoint.write_bytes(b"not a model")

    def reject_checkpoint(_path):
        raise ValueError("invalid checkpoint")

    monkeypatch.setattr(YOLOv8PersonDetector, "_load_model", staticmethod(reject_checkpoint))
    with pytest.raises(RuntimeError, match="Could not load pretrained YOLO weights"):
        YOLOv8PersonDetector.load(checkpoint)


def test_relative_model_path_is_resolved_from_project_root():
    assert Settings().person_model_path == Path("models/yolov8n.pt")
    assert resolve_project_path(Settings().person_model_path) == PROJECT_ROOT / "models" / "yolov8n.pt"
