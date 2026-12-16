"""Frame and elapsed-time sampling over decoded presentation timestamps."""

from __future__ import annotations

from collections import Counter
import math
from typing import Any


class TimestampAwareSampler:
    """Select decoded frames without synthesizing timestamps or frames.

    Exactly one policy is active: a backward-compatible decoded-frame stride,
    or a caller-supplied elapsed-time interval. Time thresholds are required
    inputs for elapsed mode; this class does not choose defaults for them.
    """

    VALID_TIMESTAMP_STATUSES = {"first", "monotonic"}

    def __init__(self, *, frame_stride: int = 1,
                 elapsed_interval_seconds: float | None = None,
                 large_gap_threshold_seconds: float | None = None):
        if frame_stride < 1:
            raise ValueError("frame_stride must be at least 1")
        if elapsed_interval_seconds is not None and elapsed_interval_seconds <= 0:
            raise ValueError("elapsed_interval_seconds must be positive")
        if large_gap_threshold_seconds is not None and large_gap_threshold_seconds <= 0:
            raise ValueError("large_gap_threshold_seconds must be positive")
        self.frame_stride = int(frame_stride)
        self.elapsed_interval_seconds = elapsed_interval_seconds
        self.large_gap_threshold_seconds = large_gap_threshold_seconds
        self.last_valid_timestamp: float | None = None
        self.last_sample_timestamp: float | None = None
        self.samples: list[int] = []
        self.decisions: list[dict[str, Any]] = []
        self.timestamp_gaps: list[dict[str, Any]] = []
        self.status_counts: Counter[str] = Counter()

    @property
    def mode(self) -> str:
        return "elapsed_time" if self.elapsed_interval_seconds is not None else "frame_stride"

    def observe(self, frame_number: int, timestamp: dict[str, Any]) -> bool:
        """Return whether to infer on this original one-based decoded frame."""
        frame_number = int(frame_number)
        status = str(timestamp.get("timestamp_status", "missing"))
        value = timestamp.get("timestamp_seconds")
        value = float(value) if value is not None else None
        self.status_counts[status] += 1
        if (value is not None and self.last_valid_timestamp is not None
                and status in self.VALID_TIMESTAMP_STATUSES):
            delta = value - self.last_valid_timestamp
            gap = {"after_frame_number": frame_number - 1,
                   "before_frame_number": frame_number,
                   "elapsed_seconds": delta,
                   "threshold_seconds": self.large_gap_threshold_seconds}
            if (delta > 0 and self.large_gap_threshold_seconds is not None
                    and delta - self.large_gap_threshold_seconds
                    > max(1e-6, self.large_gap_threshold_seconds * 1e-6)):
                self.timestamp_gaps.append(gap)
        if value is not None and status in self.VALID_TIMESTAMP_STATUSES:
            self.last_valid_timestamp = value

        if self.mode == "frame_stride":
            selected = (frame_number - 1) % self.frame_stride == 0
            reason = "frame_stride" if selected else "frame_stride_skip"
        elif value is None or status not in self.VALID_TIMESTAMP_STATUSES:
            selected = False
            reason = f"timestamp_{status}_skip"
            # A broken timestamp sequence starts a new elapsed-time sampling run.
            self.last_sample_timestamp = None
        elif self.last_sample_timestamp is None:
            selected = True
            reason = "first_valid_timestamp_after_start_or_discontinuity"
        elif (value - self.last_sample_timestamp >= float(self.elapsed_interval_seconds)
              or math.isclose(value - self.last_sample_timestamp,
                              float(self.elapsed_interval_seconds),
                              rel_tol=1e-9, abs_tol=1e-9)):
            selected = True
            reason = "elapsed_interval_reached"
        else:
            selected = False
            reason = "elapsed_interval_not_reached"

        if selected:
            self.samples.append(frame_number)
            if self.mode == "elapsed_time":
                self.last_sample_timestamp = value
        self.decisions.append({"frame_number": frame_number,
                               "timestamp_seconds": value,
                               "timestamp_status": status,
                               "selected": selected,
                               "reason": reason})
        return selected

    def summary(self) -> dict[str, Any]:
        intervals = []
        samples = set(self.samples)
        previous_sample = None
        skipped = []
        for decision in self.decisions:
            frame = decision["frame_number"]
            if decision["selected"]:
                if previous_sample is not None and frame > previous_sample + 1:
                    before = next((item for item in self.decisions
                                   if item["frame_number"] == previous_sample), None)
                    skipped.append({
                        "after_sample_frame": previous_sample,
                        "before_sample_frame": frame,
                        "skipped_frame_start": previous_sample + 1,
                        "skipped_frame_end": frame - 1,
                        "skipped_frame_count": frame - previous_sample - 1,
                        "elapsed_seconds": (decision["timestamp_seconds"] - before["timestamp_seconds"]
                                            if before and decision["timestamp_seconds"] is not None
                                            and before["timestamp_seconds"] is not None else None),
                    })
                previous_sample = frame
        return {
            "mode": self.mode,
            "frame_stride": self.frame_stride if self.mode == "frame_stride" else None,
            "elapsed_interval_seconds": self.elapsed_interval_seconds,
            "large_gap_threshold_seconds": self.large_gap_threshold_seconds,
            "sampled_frame_numbers": list(self.samples),
            "sampled_frame_count": len(self.samples),
            "skipped_frame_intervals": skipped,
            "large_pts_gaps": list(self.timestamp_gaps),
            "timestamp_status_counts": dict(self.status_counts),
            "decision_counts": dict(Counter(item["reason"] for item in self.decisions)),
            "decoded_frame_count": len(self.decisions),
            "unselected_frame_count": len(self.decisions) - len(samples),
        }
