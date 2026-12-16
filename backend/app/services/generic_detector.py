"""Small adapter for additional YOLO detection checkpoints."""

from pathlib import Path
from typing import Any

import numpy as np


class GenericYOLODetector:
    def __init__(self, model: Any, categories: dict[int, str], input_size: int = 640,
                 confidence_threshold: float = 0.5):
        self.model = model
        self.categories = categories
        self.input_size = input_size
        self.confidence_threshold = confidence_threshold

    @classmethod
    def load(cls, weights_path: Path, input_size: int, confidence_threshold: float,
             required_categories: set[str]):
        weights_path = Path(weights_path)
        if not weights_path.is_file():
            raise FileNotFoundError(f"YOLO weights are missing at '{weights_path}'")
        from ultralytics import YOLO
        model = YOLO(str(weights_path), task="detect")
        names = model.names.items() if isinstance(model.names, dict) else enumerate(model.names)
        categories = {int(index): str(name).strip().lower() for index, name in names}
        missing = required_categories - set(categories.values())
        if missing:
            raise ValueError(f"Model is missing required labels: {sorted(missing)}")
        return cls(model, categories, input_size, confidence_threshold)

    def detect(self, frame: np.ndarray, frame_number: int) -> list[dict[str, Any]]:
        results = self.model.predict(source=frame, imgsz=self.input_size,
                                     conf=self.confidence_threshold, device="cpu", verbose=False)
        detections = []
        for result in results or []:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            ids = self._numpy(boxes.cls).reshape(-1)
            confidences = self._numpy(boxes.conf).reshape(-1)
            coordinates = self._numpy(boxes.xyxy).reshape(-1, 4)
            for class_id, confidence, bbox in zip(ids, confidences, coordinates):
                category = self.categories.get(int(class_id))
                if category is None:
                    continue
                detections.append({"category": category, "confidence": round(float(confidence), 6),
                                   "bbox": [round(float(value), 2) for value in bbox],
                                   "frame_number": int(frame_number)})
        return detections

    @staticmethod
    def _numpy(value):
        if hasattr(value, "detach"):
            value = value.detach()
        if hasattr(value, "cpu"):
            value = value.cpu()
        if hasattr(value, "numpy"):
            value = value.numpy()
        return np.asarray(value)
