"""Conservative, deterministic verification of persisted frame detections."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from app.database.repository import IncidentRepository


class EventVerifier:
    """Group raw detections per session/category and require repeated frame support."""

    CATEGORIES = {"person", "fire", "smoke"}

    def __init__(self, min_support_frames: int = 8, window_frames: int = 30):
        if min_support_frames < 1:
            raise ValueError("min_support_frames must be at least 1")
        if window_frames < 1:
            raise ValueError("window_frames must be at least 1")
        self.min_support_frames = min_support_frames
        self.window_frames = window_frames

    def verify(self, session_id: str, detections: list[dict[str, Any]],
               incidents: IncidentRepository) -> list[tuple[dict[str, Any], bool]]:
        """Create/link qualifying events; return (incident, newly_created) pairs."""
        by_category: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for detection in detections:
            category = detection.get("category")
            if category in self.CATEGORIES and detection.get("detection_id") is not None:
                by_category[category].append(detection)

        verified: list[tuple[dict[str, Any], bool]] = []
        for category in sorted(by_category):
            records = sorted(by_category[category],
                             key=lambda item: (int(item["frame_number"]), int(item["detection_id"])))
            for support in self._windows(records):
                if len({int(item["frame_number"]) for item in support}) < self.min_support_frames:
                    continue

                per_frame_confidence: dict[int, float] = {}
                for item in support:
                    frame = int(item["frame_number"])
                    per_frame_confidence[frame] = max(
                        per_frame_confidence.get(frame, 0.0), float(item["confidence"])
                    )
                first_frame = min(per_frame_confidence)
                last_frame = max(per_frame_confidence)
                first_detection_id = min(
                    int(item["detection_id"]) for item in support
                    if int(item["frame_number"]) == first_frame
                )
                verification_key = f"{session_id}:{category}:{first_detection_id}"
                now = datetime.now(timezone.utc)
                incident, created = incidents.create_verified(
                    {
                        "category": category,
                        "confidence": sum(per_frame_confidence.values()) / len(per_frame_confidence),
                        "timestamp": now,
                        "session_id": session_id,
                        "evidence_reference": f"session:{session_id}:frames:{first_frame}-{last_frame}",
                        "review_status": "pending",
                        "mode": "simulation",
                    },
                    verification_key=verification_key,
                    detection_ids=[int(item["detection_id"]) for item in support],
                )
                verified.append((incident, created))
        return verified

    def _windows(self, records: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        """Partition category records into bounded frame windows anchored at first evidence."""
        windows: list[list[dict[str, Any]]] = []
        index = 0
        while index < len(records):
            first_frame = int(records[index]["frame_number"])
            end = index + 1
            while end < len(records) and int(records[end]["frame_number"]) - first_frame < self.window_frames:
                end += 1
            windows.append(records[index:end])
            index = end
        return windows


class EventConsolidator:
    """Merge adjacent experimental event windows without changing raw evidence."""

    def __init__(self, maximum_event_gap_seconds: float):
        if maximum_event_gap_seconds <= 0:
            raise ValueError("maximum_event_gap_seconds must be positive")
        self.maximum_event_gap_seconds = float(maximum_event_gap_seconds)

    def consolidate(self, windows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ordered = sorted(windows, key=lambda item: (
            item["category"], float(item["start_seconds"]), int(item["first_detection_id"])
        ))
        result: list[dict[str, Any]] = []
        for window in ordered:
            if (result and result[-1]["category"] == window["category"]
                    and result[-1].get("track_segment") == window.get("track_segment")
                    and float(window["start_seconds"]) - float(result[-1]["end_seconds"])
                    <= self.maximum_event_gap_seconds):
                current = result[-1]
                current["end_seconds"] = max(float(current["end_seconds"]), float(window["end_seconds"]))
                current["records"].extend(window["records"])
            else:
                result.append({**window, "records": list(window["records"])})
        for item in result:
            unique = {int(record["detection_id"]): record for record in item["records"]}
            item["records"] = sorted(unique.values(), key=lambda row: (
                int(row["frame_number"]), int(row["detection_id"])
            ))
        return result


class TimestampEventVerifier:
    """Experimental PTS-aware verifier with caller-supplied temporal policy.

    A missing, duplicate, non-monotonic, or too-distant timestamp breaks a
    track. Qualifying windows are consolidated using the separately supplied
    gap, and incidents link to every supporting raw detection.
    """

    CATEGORIES = EventVerifier.CATEGORIES
    VALID_STATUSES = {"valid", "first", "monotonic"}

    def __init__(self, *, min_observations: int, verification_duration_seconds: float,
                 max_gap_seconds: float, consolidation_gap_seconds: float):
        if min_observations < 1:
            raise ValueError("min_observations must be at least 1")
        if verification_duration_seconds <= 0:
            raise ValueError("verification_duration_seconds must be positive")
        if max_gap_seconds <= 0:
            raise ValueError("max_gap_seconds must be positive")
        self.min_observations = int(min_observations)
        self.verification_duration_seconds = float(verification_duration_seconds)
        self.max_gap_seconds = float(max_gap_seconds)
        self.consolidation_gap_seconds = float(consolidation_gap_seconds)
        self.consolidator = EventConsolidator(self.consolidation_gap_seconds)

    def _segments(self, records: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        by_frame: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for record in records:
            by_frame[int(record["frame_number"])].append(record)
        observations = []
        for frame_number, frame_records in sorted(by_frame.items()):
            valid = [item for item in frame_records
                     if item.get("timestamp_seconds") is not None
                     and item.get("timestamp_status", "valid") in self.VALID_STATUSES]
            if not valid:
                observations.append({"frame_number": frame_number, "records": frame_records,
                                     "timestamp_seconds": None, "invalid": True})
                continue
            values = {float(item["timestamp_seconds"]) for item in valid}
            if len(values) != 1:
                observations.append({"frame_number": frame_number, "records": frame_records,
                                     "timestamp_seconds": None, "invalid": True})
                continue
            observations.append({"frame_number": frame_number, "records": frame_records,
                                 "timestamp_seconds": values.pop(), "invalid": False})

        segments: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        previous_time: float | None = None
        for observation in observations:
            timestamp = observation["timestamp_seconds"]
            discontinuity = (observation["invalid"] or
                             (previous_time is not None and timestamp is not None and
                              (timestamp <= previous_time or
                               timestamp - previous_time > self.max_gap_seconds)))
            if discontinuity:
                if current:
                    segments.append(current)
                current = []
                previous_time = None
                if observation["invalid"]:
                    continue
            current.append(observation)
            previous_time = timestamp
        if current:
            segments.append(current)
        return segments

    def _qualifying_windows(self, category: str,
                            records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        category_records = [item for item in records if item.get("category") == category
                            and item.get("detection_id") is not None]
        category_records.sort(key=lambda item: (int(item["frame_number"]), int(item["detection_id"])))
        windows: list[dict[str, Any]] = []
        for segment_number, segment in enumerate(self._segments(category_records)):
            index = 0
            while index < len(segment):
                start_time = float(segment[index]["timestamp_seconds"])
                end = index + 1
                while (end < len(segment) and
                       float(segment[end]["timestamp_seconds"]) - start_time
                       < self.verification_duration_seconds):
                    end += 1
                observations = segment[index:end]
                if len(observations) >= self.min_observations:
                    support = [record for observation in observations
                               for record in observation["records"]
                               if record.get("detection_id") is not None]
                    support.sort(key=lambda item: (int(item["frame_number"]), int(item["detection_id"])))
                    if support:
                        windows.append({
                            "category": category,
                            "start_seconds": start_time,
                            "end_seconds": float(observations[-1]["timestamp_seconds"]),
                            "first_detection_id": min(int(item["detection_id"]) for item in support),
                            "track_segment": segment_number,
                            "records": support,
                        })
                # Non-overlapping windows retain deterministic evidence partitions.
                index = end
        return windows

    def verify(self, session_id: str, detections: list[dict[str, Any]],
               incidents: IncidentRepository) -> list[tuple[dict[str, Any], bool]]:
        windows = [window for category in sorted(self.CATEGORIES)
                   for window in self._qualifying_windows(category, detections)]
        events = self.consolidator.consolidate(windows)
        verified = []
        for event in events:
            records = event["records"]
            frames = sorted({int(item["frame_number"]) for item in records})
            confidence_by_frame: dict[int, float] = {}
            for item in records:
                frame = int(item["frame_number"])
                confidence_by_frame[frame] = max(confidence_by_frame.get(frame, 0.0),
                                                 float(item["confidence"]))
            first_id = min(int(item["detection_id"]) for item in records)
            key = f"timestamp:{session_id}:{event['category']}:{first_id}"
            incident, created = incidents.create_verified({
                "category": event["category"],
                "confidence": sum(confidence_by_frame.values()) / len(confidence_by_frame),
                "timestamp": datetime.now(timezone.utc),
                "session_id": session_id,
                "evidence_reference": (
                    f"session:{session_id}:frames:{frames[0]}-{frames[-1]}:"
                    f"pts:{event['start_seconds']:.17g}-{event['end_seconds']:.17g}"
                ),
                "review_status": "pending",
                "mode": "simulation",
            }, verification_key=key,
                detection_ids=sorted({int(item["detection_id"]) for item in records}))
            verified.append((incident, created))
        return verified
