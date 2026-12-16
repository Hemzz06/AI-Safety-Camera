import cv2
import numpy as np

from app.services.video_profiler import VideoProfiler


class Capture:
    def __init__(self, *, frame_count=2):
        self.values = {
            cv2.CAP_PROP_FRAME_WIDTH: 1280,
            cv2.CAP_PROP_FRAME_HEIGHT: 720,
            cv2.CAP_PROP_FPS: 25,
            cv2.CAP_PROP_FRAME_COUNT: frame_count,
            cv2.CAP_PROP_FOURCC: cv2.VideoWriter_fourcc(*"mp4v"),
            cv2.CAP_PROP_POS_MSEC: 0,
        }

    def get(self, prop):
        return self.values.get(prop, 0)


def test_profiler_uses_actual_frame_size_and_preserves_presentation_timestamps():
    capture = Capture()
    profiler = VideoProfiler(capture, "clip.mp4")

    first = profiler.observe_frame(np.zeros((720, 1280, 3), dtype=np.uint8), 1)
    capture.values[cv2.CAP_PROP_POS_MSEC] = 40
    second = profiler.observe_frame(np.zeros((720, 1280, 3), dtype=np.uint8), 2)
    profile = profiler.snapshot(reached_eof=True)

    assert first == (0.0, "opencv_pos_msec")
    assert second == (0.04, "opencv_pos_msec")
    assert profile["width"] == 1280
    assert profile["height"] == 720
    assert profile["fps"] == 25
    assert profile["codec_fourcc"] == "mp4v"
    assert profile["orientation"] == "landscape"
    assert profile["aspect_ratio"] == 1.777778
    assert profile["duration_seconds"] == 0.08
    assert profile["incomplete"] is False
    assert profile["first_presentation_timestamp_seconds"] == 0.0
    assert profile["last_presentation_timestamp_seconds"] == 0.04


def test_profiler_reports_short_decode_as_incomplete_and_marks_duplicate_pts():
    capture = Capture(frame_count=4)
    profiler = VideoProfiler(capture)
    profiler.observe_frame(np.zeros((720, 1280, 3), dtype=np.uint8), 1)
    profiler.observe_frame(np.zeros((720, 1280, 3), dtype=np.uint8), 2)
    profile = profiler.snapshot(reached_eof=True)

    assert profile["decoded_frame_count"] == 2
    assert profile["incomplete"] is True
    assert "2 of 4" in profile["decode_errors"][0]
    assert profile["duplicate_timestamp_count"] == 1
    assert profile["non_monotonic_timestamp_count"] == 0
