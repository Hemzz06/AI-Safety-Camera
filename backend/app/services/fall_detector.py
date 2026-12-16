"""Pose-based fall candidate detector using body-box orientation."""
from pathlib import Path
from typing import Any

from .generic_detector import GenericYOLODetector


class FallDetector:
    def __init__(self, model: Any, confidence_threshold: float = 0.45):
        self.model = model
        self.confidence_threshold = confidence_threshold

    @classmethod
    def load(cls, weights_path: Path, confidence_threshold: float = 0.45):
        from ultralytics import YOLO
        path = Path(weights_path)
        if not path.is_file():
            raise FileNotFoundError(f"Pose weights are missing at '{path}'")
        model = YOLO(str(path), task="pose")
        return cls(model, confidence_threshold)

    def detect(self, frame, frame_number: int) -> list[dict[str, Any]]:
        results = self.model.predict(source=frame, imgsz=416, conf=self.confidence_threshold,
                                     device="cpu", verbose=False)
        detections = []
        for result in results or []:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue
            coords = GenericYOLODetector._numpy(boxes.xyxy).reshape(-1, 4)
            confidences = GenericYOLODetector._numpy(boxes.conf).reshape(-1)
            for confidence, bbox in zip(confidences, coords):
                x1, y1, x2, y2 = [float(value) for value in bbox]
                width, height = max(x2 - x1, 1.0), max(y2 - y1, 1.0)
                if width > height * 1.85:
                    detections.append({"category": "fall", "confidence": round(float(confidence), 6),
                                       "bbox": [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
                                       "frame_number": int(frame_number)})
        return detections
