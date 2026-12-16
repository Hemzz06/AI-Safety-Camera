"""Optional adaptive sliced inference built on the configured FireSmokeDetector."""

from __future__ import annotations

import math
from typing import Any

import numpy as np


def _tile_starts(length: int, tile_size: int, overlap: float) -> list[int]:
    if length <= tile_size:
        return [0]
    step = max(1, int(round(tile_size * (1.0 - overlap))))
    final_start = length - tile_size
    intervals = max(1, math.ceil(final_start / step))
    # Distribute the minimum number of tiles evenly so the final edge adjustment
    # does not create a tiny gap followed by an unnecessarily huge overlap.
    return sorted({int(round(index * final_start / intervals))
                   for index in range(intervals + 1)})


def _iou(first: list[float], second: list[float]) -> float:
    x1, y1 = max(first[0], second[0]), max(first[1], second[1])
    x2, y2 = min(first[2], second[2]), min(first[3], second[3])
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, first[2] - first[0]) * max(0.0, first[3] - first[1])
    area_b = max(0.0, second[2] - second[0]) * max(0.0, second[3] - second[1])
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


class AdaptiveTiledInference:
    """Run full-frame inference when detail is insufficient for tiling.

    Tiling is used only when both source dimensions exceed tile_size. Tiles are
    never upscaled to manufacture detail; model preprocessing remains the same
    as FireSmokeDetector. Cross-tile duplicates are suppressed class-wise.
    """

    def __init__(self, detector: Any, tile_size: int = 640, overlap: float = 0.20,
                 merge_iou: float = 0.55):
        if tile_size <= 0:
            raise ValueError("tile_size must be positive")
        if not 0 <= overlap < 1:
            raise ValueError("overlap must be in [0, 1)")
        if not 0 < merge_iou <= 1:
            raise ValueError("merge_iou must be in (0, 1]")
        self.detector = detector
        self.tile_size = int(tile_size)
        self.overlap = float(overlap)
        self.merge_iou = float(merge_iou)

    def detect(self, frame: np.ndarray, frame_number: int) -> dict[str, Any]:
        if frame is None or frame.size == 0:
            raise ValueError("Cannot run tiled detection on an empty frame")
        height, width = frame.shape[:2]
        if width <= self.tile_size or height <= self.tile_size:
            return {
                "detections": self.detector.detect(frame, frame_number),
                "tile_count": 0,
                "tile_coordinates": [],
                "used_tiling": False,
                "inference_units": 1,
            }

        detections = []
        tile_coordinates = []
        tile_index = 0
        for top in _tile_starts(height, self.tile_size, self.overlap):
            for left in _tile_starts(width, self.tile_size, self.overlap):
                tile_index += 1
                tile_coordinates.append({"left": left, "top": top,
                                         "width": min(self.tile_size, width - left),
                                         "height": min(self.tile_size, height - top)})
                tile = frame[top:top + self.tile_size, left:left + self.tile_size]
                for detection in self.detector.detect(tile, frame_number):
                    bbox = detection["bbox"]
                    mapped = dict(detection)
                    mapped["bbox"] = [
                        round(max(0.0, min(float(width), float(bbox[0]) + left)), 2),
                        round(max(0.0, min(float(height), float(bbox[1]) + top)), 2),
                        round(max(0.0, min(float(width), float(bbox[2]) + left)), 2),
                        round(max(0.0, min(float(height), float(bbox[3]) + top)), 2),
                    ]
                    mapped["tile_index"] = tile_index
                    if mapped["bbox"][2] > mapped["bbox"][0] and mapped["bbox"][3] > mapped["bbox"][1]:
                        detections.append(mapped)
        return {
            "detections": self._suppress_duplicates(detections),
            "tile_count": tile_index,
            "tile_coordinates": tile_coordinates,
            "used_tiling": True,
            "inference_units": tile_index,
        }

    def _suppress_duplicates(self, detections: list[dict]) -> list[dict]:
        kept: list[dict] = []
        for category in ("fire", "smoke"):
            ordered = sorted(
                (item for item in detections if item.get("category") == category),
                key=lambda item: float(item.get("confidence", 0.0)), reverse=True,
            )
            category_kept: list[dict] = []
            for item in ordered:
                if any(_iou(item["bbox"], prior["bbox"]) >= self.merge_iou
                       for prior in category_kept):
                    continue
                category_kept.append(item)
            kept.extend(category_kept)
        return sorted(kept, key=lambda item: (item["frame_number"], item["category"],
                                               -float(item["confidence"]), item.get("tile_index", 0)))
