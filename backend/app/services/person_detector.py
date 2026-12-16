"""Inference and result parsing for a pretrained Ultralytics YOLO detect model."""

import threading
from pathlib import Path
from typing import Any

import numpy as np


class YOLOv8PersonDetector:
    def __init__(self, model: Any, person_class_id: int, input_size: int = 640,
                 confidence_threshold: float = 0.25):
        self.model = model
        self.person_class_id = person_class_id
        self.input_size = input_size
        self.confidence_threshold = confidence_threshold
        self._inference_lock = threading.Lock()

    @classmethod
    def load(cls, weights_path: Path, input_size: int = 640,
             confidence_threshold: float = 0.25) -> "YOLOv8PersonDetector":
        weights_path = Path(weights_path)
        if not weights_path.is_file():
            raise FileNotFoundError(f"Pretrained YOLO weights are missing at '{weights_path}'")
        if input_size <= 0:
            raise ValueError("Model input size must be positive")
        if not 0 < confidence_threshold <= 1:
            raise ValueError("Person confidence threshold must be in (0, 1]")

        try:
            model = cls._load_model(weights_path)
            if getattr(model, "task", "detect") != "detect":
                raise ValueError(f"Expected an object detection model, got task '{model.task}'")
            names = model.names
            name_items = names.items() if isinstance(names, dict) else enumerate(names)
            person_ids = [int(class_id) for class_id, name in name_items if str(name).lower() == "person"]
            if not person_ids:
                raise ValueError("Loaded model does not contain a COCO 'person' class")
            return cls(model, person_ids[0], input_size, confidence_threshold)
        except Exception as exc:
            raise RuntimeError(f"Could not load pretrained YOLO weights at '{weights_path}': {exc}") from exc

    @staticmethod
    def _load_model(weights_path: Path):
        # Imported lazily so the API can still start and report model unavailable
        # if the optional inference dependency has not been installed.
        from ultralytics import YOLO

        return YOLO(str(weights_path), task="detect")

    def detect(self, frame: np.ndarray, frame_number: int) -> list[dict[str, Any]]:
        if frame is None or frame.size == 0:
            raise ValueError("Cannot run person detection on an empty frame")
        with self._inference_lock:
            results = self.model.predict(
                source=frame,
                imgsz=self.input_size,
                conf=self.confidence_threshold,
                classes=[self.person_class_id],
                device="cpu",
                verbose=False,
            )
        return self.parse_results(results, frame_number, self.person_class_id)

    @classmethod
    def parse_results(cls, results, frame_number: int, person_class_id: int) -> list[dict[str, Any]]:
        """Convert Ultralytics Results into the API's per-frame person detection records."""
        detections: list[dict[str, Any]] = []
        for result in results or []:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            class_ids = cls._as_numpy(boxes.cls).reshape(-1)
            confidences = cls._as_numpy(boxes.conf).reshape(-1)
            coordinates = cls._as_numpy(boxes.xyxy).reshape(-1, 4)
            for class_id, confidence, bbox in zip(class_ids, confidences, coordinates):
                if int(class_id) != person_class_id:
                    continue
                detections.append({
                    "category": "person",
                    "confidence": round(float(confidence), 6),
                    "bbox": [round(float(value), 2) for value in bbox],
                    "frame_number": int(frame_number),
                })
        return detections

    @staticmethod
    def _as_numpy(value) -> np.ndarray:
        if hasattr(value, "detach"):
            value = value.detach()
        if hasattr(value, "cpu"):
            value = value.cpu()
        if hasattr(value, "numpy"):
            value = value.numpy()
        return np.asarray(value)
