"""Inference and class-name mapping for pretrained fire/smoke YOLO weights."""

import threading
from pathlib import Path
from typing import Any

import numpy as np


class FireSmokeDetector:
    REQUIRED_CLASSES = ("fire", "smoke")

    def __init__(self, model: Any, class_ids: dict[str, int], input_size: int = 640,
                 confidence_threshold: float = 0.25):
        self.model = model
        self.class_ids = dict(class_ids)
        self.input_size = input_size
        self.confidence_threshold = confidence_threshold
        self._inference_lock = threading.Lock()

    @classmethod
    def load(cls, weights_path: Path, input_size: int = 640,
             confidence_threshold: float = 0.25) -> "FireSmokeDetector":
        weights_path = Path(weights_path)
        if not weights_path.is_file():
            raise FileNotFoundError(f"Pretrained fire/smoke weights are missing at '{weights_path}'")
        if input_size <= 0:
            raise ValueError("Model input size must be positive")
        if not 0 < confidence_threshold <= 1:
            raise ValueError("Fire/smoke confidence threshold must be in (0, 1]")

        try:
            model = cls._load_model(weights_path)
            if getattr(model, "task", "detect") != "detect":
                raise ValueError(f"Expected an object detection model, got task '{model.task}'")
            names = model.names
            name_items = names.items() if isinstance(names, dict) else enumerate(names)
            class_ids = {str(name).strip().lower(): int(class_id) for class_id, name in name_items}
            missing = [name for name in cls.REQUIRED_CLASSES if name not in class_ids]
            if missing:
                raise ValueError(
                    f"Model labels {sorted(class_ids)} do not contain required classes {missing}"
                )
            return cls(model, class_ids, input_size, confidence_threshold)
        except Exception as exc:
            raise RuntimeError(f"Could not load fire/smoke model at '{weights_path}': {exc}") from exc

    @staticmethod
    def _load_model(weights_path: Path):
        from ultralytics import YOLO

        return YOLO(str(weights_path), task="detect")

    def detect(self, frame: np.ndarray, frame_number: int) -> list[dict[str, Any]]:
        if frame is None or frame.size == 0:
            raise ValueError("Cannot run fire/smoke detection on an empty frame")
        with self._inference_lock:
            results = self.model.predict(
                source=frame,
                imgsz=self.input_size,
                conf=self.confidence_threshold,
                classes=sorted(self.class_ids.values()),
                device="cpu",
                verbose=False,
            )
        return self.parse_results(results, frame_number, self.class_ids)

    @classmethod
    def parse_results(cls, results, frame_number: int,
                      class_ids: dict[str, int]) -> list[dict[str, Any]]:
        id_to_category = {int(class_id): name for name, class_id in class_ids.items()}
        detections: list[dict[str, Any]] = []
        for result in results or []:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            ids = cls._as_numpy(boxes.cls).reshape(-1)
            confidences = cls._as_numpy(boxes.conf).reshape(-1)
            coordinates = cls._as_numpy(boxes.xyxy).reshape(-1, 4)
            for class_id, confidence, bbox in zip(ids, confidences, coordinates):
                category = id_to_category.get(int(class_id))
                if category not in cls.REQUIRED_CLASSES:
                    continue
                detections.append({
                    "category": category,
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
