"""Resolution-aware metadata and per-frame timestamp profiling for OpenCV videos."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np


def _safe_get(capture: Any, prop: int, default: float = 0.0) -> float:
    try:
        value = float(capture.get(prop))
        return value if math.isfinite(value) else default
    except (AttributeError, TypeError, ValueError, cv2.error):
        return default


def _fourcc_text(value: float) -> str | None:
    integer = int(value)
    if integer <= 0:
        return None
    raw = bytes((integer >> (8 * index)) & 0xFF for index in range(4))
    text = raw.decode("ascii", errors="replace").rstrip("\x00 ")
    return text if text and all(char.isprintable() for char in text) else None


class VideoProfiler:
    """Collect source metadata and preserve the timestamp for each decoded frame.

    OpenCV does not expose decoder-specific error codes consistently. A short
    decode is therefore reported as incomplete with an explanatory decode
    warning rather than being silently called corrupt.
    """

    def __init__(self, capture: Any, source_path: str | Path | None = None):
        self.capture = capture
        self.source_path = str(source_path) if source_path is not None else None
        self.reported_width = max(0, int(_safe_get(capture, cv2.CAP_PROP_FRAME_WIDTH)))
        self.reported_height = max(0, int(_safe_get(capture, cv2.CAP_PROP_FRAME_HEIGHT)))
        self.fps = _safe_get(capture, cv2.CAP_PROP_FPS)
        if self.fps <= 0:
            self.fps = None
        self.reported_frame_count = max(0, int(_safe_get(capture, cv2.CAP_PROP_FRAME_COUNT)))
        self.codec = _fourcc_text(_safe_get(capture, cv2.CAP_PROP_FOURCC))
        self.rotation_degrees = int(_safe_get(
            capture, getattr(cv2, "CAP_PROP_ORIENTATION_META", -1), 0.0
        ))
        self.width: int | None = None
        self.height: int | None = None
        self.decoded_frame_count = 0
        self.first_timestamp_seconds: float | None = None
        self.last_timestamp_seconds: float | None = None
        self.timestamp_sources: set[str] = set()
        self.timestamp_status_counts: dict[str, int] = {}
        self.timestamp_precision_values: list[str] = []
        self.non_monotonic_timestamp_count = 0
        self.duplicate_timestamp_count = 0
        self.missing_timestamp_count = 0
        self.dimension_change_count = 0
        self._previous_timestamp: float | None = None

    def timestamp_after_read(self, frame_number: int) -> tuple[float | None, str]:
        """Return the timestamp OpenCV reports; never synthesize a missing PTS."""
        milliseconds = _safe_get(self.capture, cv2.CAP_PROP_POS_MSEC, -1.0)
        if milliseconds < 0:
            return None, "unavailable"
        timestamp = milliseconds / 1000.0
        return timestamp, "opencv_pos_msec"

    def observe_frame_record(self, frame: np.ndarray, frame_number: int) -> dict[str, Any]:
        """Record original frame coordinates and timestamp status/provenance."""
        if frame is None or frame.size == 0:
            raise ValueError("Cannot profile an empty decoded frame")
        height, width = frame.shape[:2]
        if self.width is None:
            self.width, self.height = int(width), int(height)
        elif (width, height) != (self.width, self.height):
            self.dimension_change_count += 1
        self.decoded_frame_count = max(self.decoded_frame_count, int(frame_number))

        timestamp, source = self.timestamp_after_read(frame_number)
        if timestamp is None:
            status = "missing"
            self.missing_timestamp_count += 1
        elif self._previous_timestamp is None:
            status = "first"
        elif timestamp == self._previous_timestamp:
            status = "duplicate"
            self.duplicate_timestamp_count += 1
        elif timestamp < self._previous_timestamp:
            status = "non_monotonic"
            self.non_monotonic_timestamp_count += 1
        else:
            status = "monotonic"

        if timestamp is not None:
            self._previous_timestamp = timestamp
            self.timestamp_precision_values.append(repr(timestamp))
            if self.first_timestamp_seconds is None:
                self.first_timestamp_seconds = timestamp
            self.last_timestamp_seconds = timestamp
            self.timestamp_sources.add(source)
        self.timestamp_status_counts[status] = self.timestamp_status_counts.get(status, 0) + 1
        return {
            "frame_number": int(frame_number),
            "timestamp_seconds": timestamp,
            "timestamp_source": source,
            "timestamp_status": status,
            "timestamp_value_text": repr(timestamp) if timestamp is not None else None,
            "coordinate_space": "original_decoded_frame_pixels",
        }

    def observe_frame(self, frame: np.ndarray, frame_number: int) -> tuple[float | None, str]:
        observation = self.observe_frame_record(frame, frame_number)
        return observation["timestamp_seconds"], observation["timestamp_source"]

    def snapshot(self, *, reached_eof: bool, decode_error: str | None = None) -> dict[str, Any]:
        width = self.width or self.reported_width or None
        height = self.height or self.reported_height or None
        duration = None
        duration_source = "unavailable"
        if self.first_timestamp_seconds is not None and self.last_timestamp_seconds is not None:
            frame_duration = (1.0 / self.fps) if self.fps else 0.0
            duration = max(0.0, self.last_timestamp_seconds - self.first_timestamp_seconds) + frame_duration
            duration_source = "presentation_timestamps_plus_frame_duration"
        elif self.decoded_frame_count and self.fps:
            duration = self.decoded_frame_count / self.fps
            duration_source = "decoded_frames_over_reported_fps"

        errors = []
        if decode_error:
            errors.append(decode_error)
        if (self.reported_frame_count and self.decoded_frame_count < self.reported_frame_count
                and reached_eof):
            errors.append(
                f"Decoder stopped after {self.decoded_frame_count} of "
                f"{self.reported_frame_count} container-reported frames"
            )
        processing_warning = None
        if not reached_eof:
            processing_warning = "Profiling stopped before end of stream; video completeness is unknown"

        incomplete = bool(
            reached_eof and self.reported_frame_count
            and self.decoded_frame_count < self.reported_frame_count
        )

        return {
            "source_path": self.source_path,
            "width": width,
            "height": height,
            "reported_width": self.reported_width or None,
            "reported_height": self.reported_height or None,
            "fps": round(self.fps, 6) if self.fps else None,
            "duration_seconds": round(duration, 6) if duration is not None else None,
            "duration_source": duration_source,
            "reported_frame_count": self.reported_frame_count,
            "decoded_frame_count": self.decoded_frame_count,
            "codec_fourcc": self.codec,
            "aspect_ratio": round(width / height, 6) if width and height else None,
            "orientation": ("landscape" if width > height else "portrait" if height > width
                            else "square" if width and height else None),
            "rotation_degrees": self.rotation_degrees,
            "presentation_timestamp_source": sorted(self.timestamp_sources),
            "first_presentation_timestamp_seconds": self.first_timestamp_seconds,
            "last_presentation_timestamp_seconds": self.last_timestamp_seconds,
            "non_monotonic_timestamp_count": self.non_monotonic_timestamp_count,
            "duplicate_timestamp_count": self.duplicate_timestamp_count,
            "missing_timestamp_count": self.missing_timestamp_count,
            "timestamp_status_counts": dict(self.timestamp_status_counts),
            "timestamp_value_precision": "full Python float repr of OpenCV CAP_PROP_POS_MSEC seconds",
            "dimension_change_count": self.dimension_change_count,
            "reached_end_of_stream": bool(reached_eof),
            "incomplete": incomplete,
            "inspection_complete": bool(reached_eof),
            "processing_warning": processing_warning,
            "decode_errors": errors,
        }
