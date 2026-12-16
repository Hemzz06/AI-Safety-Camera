import numpy as np
import pytest

from app.services.tiled_inference import AdaptiveTiledInference


class DuplicateAcrossTilesDetector:
    def __init__(self):
        self.shapes = []
        self.calls = 0

    def detect(self, tile, frame_number):
        self.shapes.append(tile.shape[:2])
        call = self.calls
        self.calls += 1
        if call == 0:
            return [{"category": "fire", "confidence": 0.8,
                     "bbox": [550, 550, 650, 650], "frame_number": frame_number}]
        if call == 4:
            return [{"category": "fire", "confidence": 0.6,
                     "bbox": [230, 230, 330, 330], "frame_number": frame_number}]
        if call == 8:
            return [{"category": "smoke", "confidence": 0.7,
                     "bbox": [10, 20, 100, 110], "frame_number": frame_number}]
        return []


def test_tiled_inference_maps_boxes_and_merges_same_class_overlap_duplicates():
    detector = DuplicateAcrossTilesDetector()
    inference = AdaptiveTiledInference(detector, tile_size=640, overlap=0.2, merge_iou=0.55)
    result = inference.detect(np.zeros((1280, 1280, 3), dtype=np.uint8), frame_number=7)

    assert result["used_tiling"] is True
    assert result["tile_count"] == 9
    assert set(detector.shapes) == {(640, 640)}
    assert result["detections"] == [
        {"category": "fire", "confidence": 0.8, "bbox": [550, 550, 650, 650],
         "frame_number": 7, "tile_index": 1},
        {"category": "smoke", "confidence": 0.7, "bbox": [650, 660, 740, 750],
         "frame_number": 7, "tile_index": 9},
    ]


def test_low_resolution_uses_original_full_frame_without_upscaling():
    class Detector:
        def __init__(self): self.seen_shape = None
        def detect(self, frame, frame_number):
            self.seen_shape = frame.shape[:2]
            return []

    detector = Detector()
    frame = np.zeros((480, 1920, 3), dtype=np.uint8)
    result = AdaptiveTiledInference(detector).detect(frame, frame_number=1)

    assert result == {"detections": [], "tile_count": 0, "tile_coordinates": [],
                      "used_tiling": False, "inference_units": 1}
    assert detector.seen_shape == (480, 1920)


@pytest.mark.parametrize("kwargs", [
    {"tile_size": 0}, {"overlap": 1.0}, {"overlap": -0.1}, {"merge_iou": 0.0},
])
def test_tiled_configuration_rejects_invalid_values(kwargs):
    with pytest.raises(ValueError):
        AdaptiveTiledInference(object(), **kwargs)
