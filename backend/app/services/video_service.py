import threading
import uuid
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2

from app.database.repository import IncidentRepository, VideoSessionRepository
from app.schemas.events import EventMessage
from app.services.event_hub import EventHub
from app.services.event_verifier import EventVerifier, TimestampEventVerifier
from app.services.model_manager import ModelManager
from app.services.video_annotator import VideoAnnotator, VideoAnnotationError, VideoSourceNotFound
from app.services.video_profiler import VideoProfiler
from app.services.timestamp_sampling import TimestampAwareSampler

logger = logging.getLogger(__name__)


class SessionNotFoundError(LookupError):
    pass


class SessionNotCompletedError(RuntimeError):
    pass


class VideoService:
    def __init__(self, directory: Path, events: EventHub, models: ModelManager,
                 repository: VideoSessionRepository, incidents: IncidentRepository,
                 verifier: EventVerifier,
                 annotator: VideoAnnotator | None = None):
        self.directory = directory
        self.directory.mkdir(parents=True, exist_ok=True)
        self.events = events
        self.models = models
        self.repository = repository
        self.incidents = incidents
        self.verifier = verifier
        self.annotator = annotator or VideoAnnotator()
        self.sessions: dict[str, dict[str, Any]] = {}
        self._stops: dict[str, threading.Event] = {}
        self._active_session_ids: set[str] = set()
        self._lock = threading.RLock()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def create_session(self, path: Path, source_filename: str | None = None) -> dict[str, Any]:
        path = Path(path)
        session_id = str(uuid.uuid4())
        now = self._now()
        session = {"session_id": session_id, "source_filename": source_filename or path.name,
                   "video_path": str(path), "status": "queued", "progress": 0.0,
                   "total_frames": 0,
                   "frames_processed": 0, "person_detection_count": 0, "fire_detection_count": 0,
                   "smoke_detection_count": 0, "detections": [], "last_detections": [],
                   "annotated_video_path": None, "error": None, "created_at": now,
                   "updated_at": now, "started_at": None, "completed_at": None}
        stored_session = self.repository.create(session)
        with self._lock:
            self.sessions[session_id] = stored_session
            self._stops[session_id] = threading.Event()
        return self._snapshot(stored_session)

    def get(self, session_id: str) -> dict[str, Any] | None:
        return self.repository.get(session_id)

    def verify_session(self, session_id: str,
                       processing_config: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        """Verify persisted detections and publish only newly-created incidents."""
        if processing_config is None:
            session = self.repository.get(session_id)
            processing_config = session.get("processing_config", {}) if session else {}
        detections = self.repository.detection_records(session_id)
        if processing_config.get("verification_mode") == "timestamp":
            max_gap = processing_config["timestamp_max_gap_seconds"]
            timestamp_verifier = TimestampEventVerifier(
                min_observations=processing_config["timestamp_min_observations"],
                verification_duration_seconds=processing_config["timestamp_verification_duration_seconds"],
                max_gap_seconds=max_gap,
                consolidation_gap_seconds=(processing_config.get("timestamp_consolidation_gap_seconds")
                                           or max_gap),
            )
            verified = timestamp_verifier.verify(session_id, detections, self.incidents)
        else:
            verified = self.verifier.verify(session_id, detections, self.incidents)
        newly_created = []
        for incident, created in verified:
            if not created:
                continue
            payload = dict(incident)
            payload["supporting_detection_ids"] = self.incidents.supporting_detection_ids(
                incident["incident_id"]
            )
            newly_created.append(payload)
            self.events.publish(EventMessage(
                type="incident_created", session_id=session_id, data=payload
            ))
        return newly_created

    def verify_completed_sessions(self) -> None:
        """Idempotently reconcile completed jobs after startup."""
        for session_id in self.repository.completed_session_ids():
            session = self.repository.get(session_id)
            self.verify_session(session_id, session.get("processing_config", {}) if session else {})

    def stop(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self.sessions.get(session_id)
            if session is None:
                session = self.repository.get(session_id)
                if session is None:
                    return None
                self.sessions[session_id] = session
            persisted = self.repository.get(session_id)
            if persisted is None:
                return None
            session = persisted
            stop_event = self._stops.setdefault(session_id, threading.Event())
            if session["status"] in {"completed", "failed", "stopped"}:
                return session
            stop_event.set()
            if session["status"] == "queued" or session_id not in self._active_session_ids:
                now = self._now()
                self.repository.set_status(session_id, "stopped", updated_at=now)
                session.update(status="stopped", updated_at=now, completed_at=now)
                self.sessions[session_id] = session
            else:
                session["status"] = "processing"
            return self._snapshot(session)

    def annotated_video(self, session_id: str) -> tuple[Path, dict[str, int]]:
        with self._lock:
            # Keep the active-process cache for annotation compatibility; public status and
            # detections are always fetched from SQLite by get().
            session = self.sessions.get(session_id)
            if session is None:
                session = self.repository.get(session_id)
                if session is None:
                    raise SessionNotFoundError(session_id)
                self.sessions[session_id] = session
            if session["status"] != "completed":
                raise SessionNotCompletedError(
                    f"Session must be completed before annotation (current status: {session['status']})"
                )
            source_path = Path(session["video_path"])
            detections = [dict(item) for item in session["detections"]]
            output_path = self.directory / "annotated" / f"{session_id}.annotated.mp4"
            existing_path = session.get("annotated_video_path")

        detection_counts = self._count_categories(detections)
        if existing_path and Path(existing_path).is_file() and Path(existing_path).stat().st_size > 0:
            return Path(existing_path), detection_counts
        if not source_path.is_file():
            raise VideoSourceNotFound(f"Source video is missing: {source_path}")
        rendered_path = self.annotator.create(source_path, output_path, detections)
        now = self._now()
        self.repository.set_annotated_video_path(session_id, str(rendered_path), now)
        with self._lock:
            current_session = self.sessions.get(session_id)
            if current_session is not None:
                current_session.update(annotated_video_path=str(rendered_path), updated_at=now)
        return rendered_path, detection_counts

    @staticmethod
    def _count_categories(detections: list[dict[str, Any]]) -> dict[str, int]:
        return {category: sum(item.get("category") == category for item in detections)
                for category in ("person", "fire", "smoke")}

    @staticmethod
    def _snapshot(session: dict[str, Any]) -> dict[str, Any]:
        snapshot = dict(session)
        snapshot["detections"] = [dict(item) for item in session["detections"]]
        snapshot["last_detections"] = [dict(item) for item in session["last_detections"]]
        return snapshot

    def process(self, session_id: str, options: dict[str, Any] | None = None) -> None:
        options = dict(options or {})
        options.setdefault("sampling_mode", "frame_stride")
        options.setdefault("frame_stride", 1)
        options.setdefault("verification_mode", "frame")
        if options["sampling_mode"] == "elapsed_time" and not options.get("elapsed_interval_seconds"):
            raise ValueError("elapsed_interval_seconds is required for elapsed_time sampling")
        if options.get("verification_mode") == "timestamp":
            required = ("timestamp_min_observations", "timestamp_verification_duration_seconds",
                        "timestamp_max_gap_seconds")
            if any(options.get(name) is None for name in required):
                raise ValueError("Timestamp verification requires observation, duration, and gap settings")
        sampler = TimestampAwareSampler(
            frame_stride=int(options["frame_stride"]),
            elapsed_interval_seconds=(float(options["elapsed_interval_seconds"])
                                      if options["sampling_mode"] == "elapsed_time" else None),
            large_gap_threshold_seconds=(
                float(options.get("timestamp_max_gap_seconds") or options["elapsed_interval_seconds"])
                if options.get("timestamp_max_gap_seconds") or options["sampling_mode"] == "elapsed_time"
                else None
            ),
        )
        with self._lock:
            session = self.sessions.get(session_id)
            if session is None:
                session = self.repository.get(session_id)
                if session is None:
                    return
                self.sessions[session_id] = session
            if session["status"] in {"processing", "completed", "failed", "stopped"}:
                return
            path = session["video_path"]
            stop_event = self._stops.setdefault(session_id, threading.Event())
            self._active_session_ids.add(session_id)
            now = self._now()
            self.repository.set_processing_config(session_id, options)
            session.update(status="processing", updated_at=now, started_at=session.get("started_at") or now)
            self.repository.set_status(session_id, "processing", updated_at=now)
        self.events.publish(EventMessage(type="processing_started", session_id=session_id, data={}))
        capture = None
        profiler = None
        frames = 0
        reached_eof = False
        try:
            capture = cv2.VideoCapture(path)
            profiler = VideoProfiler(capture, path)
            if not capture.isOpened():
                raise RuntimeError("OpenCV could not open the uploaded video")
            total = profiler.reported_frame_count
            self.repository.set_total_frames(session_id, total, self._now())
            model_state = self.models.get("person_detector")
            if not model_state or not model_state.ready or model_state.model is None:
                reason = model_state.error if model_state else "person_detector is not registered"
                raise RuntimeError(f"Person detection model is unavailable: {reason}")
            fire_smoke_state = self.models.get("fire_smoke_detector")
            if not fire_smoke_state or not fire_smoke_state.ready or fire_smoke_state.model is None:
                reason = fire_smoke_state.error if fire_smoke_state else "fire_smoke_detector is not registered"
                raise RuntimeError(f"Fire/smoke detection model is unavailable: {reason}")
            dangerous_state = self.models.get("dangerous_item_detector")
            if not dangerous_state or not dangerous_state.ready or dangerous_state.model is None:
                reason = dangerous_state.error if dangerous_state else "dangerous_item_detector is not registered"
                raise RuntimeError(f"Dangerous-item detection model is unavailable: {reason}")
            person_detector = model_state.model
            fire_smoke_detector = fire_smoke_state.model
            dangerous_item_detector = dangerous_state.model
            fall_state = self.models.get("fall_detector")
            if not fall_state or not fall_state.ready or fall_state.model is None:
                reason = fall_state.error if fall_state else "fall_detector is not registered"
                raise RuntimeError(f"Fall detection model is unavailable: {reason}")
            fall_detector = fall_state.model
            while not stop_event.is_set():
                ok, frame = capture.read()
                if not ok:
                    reached_eof = True
                    break
                frames += 1
                timestamp_record = profiler.observe_frame_record(frame, frames)
                timestamp_seconds = timestamp_record["timestamp_seconds"]
                timestamp_source = timestamp_record["timestamp_source"]
                sampled = sampler.observe(frames, timestamp_record)
                person_detections = person_detector.detect(frame, frame_number=frames) if sampled else []
                fire_smoke_detections = fire_smoke_detector.detect(frame, frame_number=frames) if sampled else []
                dangerous_item_detections = dangerous_item_detector.detect(frame, frame_number=frames) if sampled else []
                fall_detections = fall_detector.detect(frame, frame_number=frames) if sampled else []
                detections = person_detections + fire_smoke_detections + dangerous_item_detections + fall_detections
                for detection in detections:
                    detection.setdefault("timestamp_seconds", timestamp_seconds)
                    detection.setdefault("timestamp_source", timestamp_record["timestamp_source"])
                    detection.setdefault("timestamp_status", timestamp_record["timestamp_status"])
                    detection.setdefault("timestamp_value_text", timestamp_record["timestamp_value_text"])
                    detection.setdefault("coordinate_space", "original_decoded_frame_pixels")
                progress = min(frames / total, 1.0) if total > 0 else 0.0
                with self._lock:
                    person_count = session["person_detection_count"] + len(person_detections)
                    fire_count = session["fire_detection_count"] + sum(
                        item["category"] == "fire" for item in fire_smoke_detections
                    )
                    smoke_count = session["smoke_detection_count"] + sum(
                        item["category"] == "smoke" for item in fire_smoke_detections
                    )
                    now = self._now()
                    self.repository.record_frame(
                        session_id, frame_number=frames, detections=detections, progress=progress,
                        frames_processed=frames, person_detection_count=person_count,
                        fire_detection_count=fire_count, smoke_detection_count=smoke_count,
                        updated_at=now, timestamp_seconds=timestamp_seconds,
                        timestamp_source=timestamp_source,
                        timestamp_status=timestamp_record["timestamp_status"],
                        timestamp_value_text=timestamp_record["timestamp_value_text"],
                    )
                    session.update(frames_processed=frames, progress=progress,
                                   person_detection_count=person_count, fire_detection_count=fire_count,
                                   smoke_detection_count=smoke_count, last_detections=detections,
                                   updated_at=now)
                    session["detections"].extend(detections)
                    counts = {category: session[f"{category}_detection_count"]
                              for category in ("person", "fire", "smoke")}
                if detections or frames == 1 or frames % 30 == 0:
                    self.events.publish(EventMessage(type="processing_progress", session_id=session_id,
                                                     data={"frames_processed": frames, "progress": progress,
                                                           "detections": detections,
                                                           "person_detections": person_detections,
                                                           "fire_smoke_detections": fire_smoke_detections,
                                                           "dangerous_item_detections": dangerous_item_detections,
                                                           "fall_detections": fall_detections,
                                                           "detection_counts": counts,
                                                           "sampled": sampled,
                                                           "timestamp": timestamp_record}))
            status = "stopped" if stop_event.is_set() else "completed"
            now = self._now()
            with self._lock:
                self.repository.set_status(session_id, status, updated_at=now,
                                           progress=1.0 if status == "completed" else None)
                session.update(status=status, updated_at=now,
                               completed_at=now, progress=1.0 if status == "completed" else session["progress"])
            if status in {"completed", "stopped"}:
                try:
                    self.verify_session(session_id)
                except Exception:
                    # Raw detections and job completion are durable; startup can retry
                    # verification for completed sessions if incident persistence failed.
                    logger.exception("Event verification failed for video session %s", session_id)
            self.events.publish(EventMessage(type="processing_completed", session_id=session_id,
                                             data={"status": status, "frames_processed": frames,
                                                   "detection_counts": {
                                                       category: session[f"{category}_detection_count"]
                                                       for category in ("person", "fire", "smoke")
                                                   }}))
        except Exception as exc:
            now = self._now()
            with self._lock:
                self.repository.set_status(session_id, "failed", error=str(exc), updated_at=now)
                session.update(status="failed", error=str(exc), updated_at=now, completed_at=now)
            self.events.publish(EventMessage(type="processing_failed", session_id=session_id, data={"error": str(exc)}))
        finally:
            if capture is not None:
                capture.release()
            if profiler is not None:
                try:
                    profile = profiler.snapshot(reached_eof=reached_eof)
                    profile["sampling"] = sampler.summary()
                    self.repository.set_video_profile(session_id, profile, self._now())
                    with self._lock:
                        session["video_profile"] = profile
                except Exception:
                    logger.exception("Could not persist video profile for session %s", session_id)
            with self._lock:
                self._active_session_ids.discard(session_id)
