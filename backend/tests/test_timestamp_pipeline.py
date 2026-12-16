from datetime import datetime, timezone

import numpy as np
import cv2
import pytest

from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import EventConsolidator, TimestampEventVerifier
from app.services.timestamp_sampling import TimestampAwareSampler
from app.services.video_profiler import VideoProfiler
from app.tools.evaluate_temporal_pipeline import _derive_time_policy
from app.schemas.sessions import ProcessRequest
from app.tools.evaluate_fire_smoke import ManifestEntry
from app.tools.evaluate_temporal_pipeline import _run_clip, build_report, write_report


class TimestampCapture:
    def __init__(self, values):
        self.values = {cv2.CAP_PROP_FRAME_WIDTH: 640, cv2.CAP_PROP_FRAME_HEIGHT: 480,
                       cv2.CAP_PROP_FPS: 30.0, cv2.CAP_PROP_FRAME_COUNT: len(values),
                       cv2.CAP_PROP_FOURCC: 0}
        self.timestamps = iter(values)
        self.current = 0

    def get(self, prop):
        if prop == cv2.CAP_PROP_POS_MSEC:
            return self.current
        return self.values.get(prop, 0)

    def next_timestamp(self):
        self.current = next(self.timestamps)


def _profile(values):
    capture = TimestampCapture(values)
    profiler = VideoProfiler(capture)
    records = []
    for frame_number in range(1, len(values) + 1):
        capture.next_timestamp()
        records.append(profiler.observe_frame_record(np.zeros((480, 640, 3), dtype=np.uint8), frame_number))
    return profiler.snapshot(reached_eof=True), records


def _time_record(frame, timestamp, status="monotonic"):
    return {"frame_number": frame, "timestamp_seconds": timestamp,
            "timestamp_status": status, "timestamp_source": "opencv_pos_msec",
            "timestamp_value_text": repr(timestamp) if timestamp is not None else None}


def _create_session(repository):
    now = datetime.now(timezone.utc).isoformat()
    repository.create({"session_id": "ts-session", "source_filename": "clip.mp4",
                       "video_path": "clip.mp4", "status": "completed", "created_at": now,
                       "updated_at": now, "progress": 1.0, "last_detections": []})


def _add(repository, frame, timestamp, status="monotonic", category="smoke"):
    repository.record_frame("ts-session", frame_number=frame,
                            detections=[{"category": category, "confidence": 0.8,
                                         "bbox": [1, 2, 8, 9], "frame_number": frame}],
                            progress=1.0, frames_processed=frame, person_detection_count=0,
                            fire_detection_count=0, smoke_detection_count=1,
                            updated_at=datetime.now(timezone.utc).isoformat(),
                            timestamp_seconds=timestamp,
                            timestamp_source="unavailable" if status == "missing" else "opencv_pos_msec",
                            timestamp_status=status,
                            timestamp_value_text=repr(timestamp) if timestamp is not None else None)


@pytest.mark.parametrize("fps", [30.0, 25.0])
def test_constant_fps_time_policy_derives_from_existing_frame_settings(fps):
    step = 1 / fps
    timestamps = [_time_record(i + 1, i * step, "first" if i == 0 else "monotonic")
                  for i in range(40)]
    policy = _derive_time_policy(timestamps, frame_stride=5, verification_window_frames=30)
    assert policy["median_pts_step_seconds"] == pytest.approx(step)
    assert policy["elapsed_sample_interval_seconds"] == pytest.approx(5 * step)
    assert policy["verification_duration_seconds"] == pytest.approx(30 * step)
    assert policy["maximum_gap_seconds"] == pytest.approx(5 * step)


def test_variable_fps_and_sparse_timestamps_use_observed_pts_deltas():
    variable = [_time_record(1, 0, "first"), _time_record(2, .04),
                _time_record(3, .10), _time_record(4, .14)]
    assert _derive_time_policy(variable, frame_stride=5,
                               verification_window_frames=30)["median_pts_step_seconds"] == pytest.approx(.04)
    sparse = [_time_record(1, 0, "first"), _time_record(2, .033),
              _time_record(3, .100), _time_record(4, .133)]
    assert _derive_time_policy(sparse, frame_stride=5,
                               verification_window_frames=30)["median_pts_step_seconds"] == pytest.approx(.033)


def test_profiler_preserves_precision_and_marks_duplicate_missing_and_nonmonotonic_pts():
    profile, rows = _profile([0.0, 33.3333333, 33.3333333, -1.0, 20.1251234])
    assert [row["timestamp_status"] for row in rows] == [
        "first", "monotonic", "duplicate", "missing", "non_monotonic"]
    assert rows[1]["timestamp_value_text"] == repr(0.0333333333)
    assert rows[3]["timestamp_seconds"] is None
    assert profile["duplicate_timestamp_count"] == 1
    assert profile["missing_timestamp_count"] == 1
    assert profile["non_monotonic_timestamp_count"] == 1


def test_timestamp_sampler_reports_skips_gaps_and_never_selects_bad_pts():
    sampler = TimestampAwareSampler(elapsed_interval_seconds=.2,
                                    large_gap_threshold_seconds=.2)
    rows = [_time_record(1, 0, "first"), _time_record(2, .1),
            _time_record(3, .1, "duplicate"), _time_record(4, None, "missing"),
            _time_record(5, .5, "first"), _time_record(6, .9),
            _time_record(7, .8, "non_monotonic"), _time_record(8, 1.0, "first")]
    selected = [i + 1 for i, row in enumerate(rows) if sampler.observe(i + 1, row)]
    assert selected == [1, 5, 6, 8]
    summary = sampler.summary()
    assert summary["timestamp_status_counts"]["missing"] == 1
    assert summary["large_pts_gaps"]
    assert summary["unselected_frame_count"] == 4


def test_elapsed_sampler_tolerates_only_floating_point_boundary_error():
    sampler = TimestampAwareSampler(elapsed_interval_seconds=5 * .04166666666666674)
    assert sampler.observe(1, _time_record(1, 0, "first"))
    assert sampler.observe(6, _time_record(6, .20833333333333331))


def test_frame_stride_keeps_backward_compatible_selection_with_timestamp_anomalies():
    sampler = TimestampAwareSampler(frame_stride=2)
    selected = [sampler.observe(i, _time_record(i, None if i == 2 else i / 25,
                                                 "missing" if i == 2 else "monotonic"))
                for i in range(1, 6)]
    assert selected == [True, False, True, False, True]


def test_timestamp_verifier_splits_large_gaps_and_consolidates_adjacent_windows(tmp_path):
    db = tmp_path / "temporal.sqlite3"
    sessions = VideoSessionRepository(db); incidents = IncidentRepository(db); _create_session(sessions)
    # Two independently qualifying windows with a short connecting gap consolidate to one event.
    for frame, pts in enumerate((0, .2, .4, .6, .8, 1.0), start=1):
        _add(sessions, frame, pts, "first" if frame == 1 else "monotonic")
    verifier = TimestampEventVerifier(min_observations=3, verification_duration_seconds=.5,
                                      max_gap_seconds=.3, consolidation_gap_seconds=.3)
    created = verifier.verify("ts-session", sessions.detection_records("ts-session"), incidents)
    assert len(created) == 1 and created[0][1]
    assert len(sessions.detection_records("ts-session")) == 6
    assert len(incidents.supporting_detection_ids(created[0][0]["incident_id"])) == 6


@pytest.mark.parametrize("timestamps", [
    [(0, "first"), (.1, "monotonic"), (.1, "duplicate"), (.2, "monotonic"), (.3, "monotonic")],
    [(0, "first"), (.1, "monotonic"), (None, "missing"), (.2, "monotonic"), (.3, "monotonic")],
    [(0, "first"), (.2, "monotonic"), (.1, "non_monotonic"), (.2, "monotonic"), (.3, "monotonic")],
])
def test_timestamp_verifier_does_not_join_across_gaps_or_invalid_pts(tmp_path, timestamps):
    db = tmp_path / "split.sqlite3"
    sessions = VideoSessionRepository(db); incidents = IncidentRepository(db); _create_session(sessions)
    for frame, (pts, status) in enumerate(timestamps, start=1):
        _add(sessions, frame, pts, status)
    verifier = TimestampEventVerifier(min_observations=3, verification_duration_seconds=10,
                                      max_gap_seconds=.5, consolidation_gap_seconds=.5)
    results = verifier.verify("ts-session", sessions.detection_records("ts-session"), incidents)
    assert results == []
    assert len(sessions.detection_records("ts-session")) == len(timestamps)


def test_timestamp_verifier_starts_new_event_after_significant_gap(tmp_path):
    db = tmp_path / "large-gap.sqlite3"
    sessions = VideoSessionRepository(db); incidents = IncidentRepository(db); _create_session(sessions)
    for frame, pts in enumerate((0, .1, 3, 3.1, 3.2), start=1):
        _add(sessions, frame, pts, "first" if frame == 1 else "monotonic")
    verifier = TimestampEventVerifier(min_observations=3, verification_duration_seconds=1,
                                      max_gap_seconds=.5, consolidation_gap_seconds=.5)
    results = verifier.verify("ts-session", sessions.detection_records("ts-session"), incidents)
    assert len(results) == 1
    assert incidents.supporting_detection_ids(results[0][0]["incident_id"]) == [3, 4, 5]


def test_consolidator_does_not_merge_across_timestamp_track_reset(tmp_path):
    db = tmp_path / "track-reset.sqlite3"
    sessions = VideoSessionRepository(db); incidents = IncidentRepository(db); _create_session(sessions)
    observations = [(0, "first"), (.1, "monotonic"), (.2, "monotonic"),
                    (None, "missing"), (.3, "monotonic"), (.4, "monotonic"), (.5, "monotonic")]
    for frame, (pts, status) in enumerate(observations, start=1):
        _add(sessions, frame, pts, status)
    verifier = TimestampEventVerifier(min_observations=3, verification_duration_seconds=.5,
                                      max_gap_seconds=1.0, consolidation_gap_seconds=1.0)
    results = verifier.verify("ts-session", sessions.detection_records("ts-session"), incidents)
    assert len(results) == 2
    assert [incidents.supporting_detection_ids(row[0]["incident_id"]) for row in results] == [
        [1, 2, 3], [5, 6, 7]]


def test_timestamp_verifier_is_idempotent_after_sqlite_and_service_restart(tmp_path):
    db = tmp_path / "restart.sqlite3"
    sessions = VideoSessionRepository(db); incidents = IncidentRepository(db); _create_session(sessions)
    for frame in range(1, 4):
        _add(sessions, frame, frame / 10, "first" if frame == 1 else "monotonic")
    verifier = TimestampEventVerifier(min_observations=3, verification_duration_seconds=1,
                                      max_gap_seconds=.5, consolidation_gap_seconds=.5)
    first = verifier.verify("ts-session", sessions.detection_records("ts-session"), incidents)
    recreated = TimestampEventVerifier(min_observations=3, verification_duration_seconds=1,
                                       max_gap_seconds=.5, consolidation_gap_seconds=.5)
    second = recreated.verify("ts-session", VideoSessionRepository(db).detection_records("ts-session"),
                              IncidentRepository(db))
    assert len(first) == 1 and first[0][1]
    assert len(second) == 1 and second[0][1] is False
    assert len(IncidentRepository(db).list()) == 1
    assert IncidentRepository(db).supporting_detection_ids(first[0][0]["incident_id"]) == [1, 2, 3]


def test_sqlite_keeps_missing_timestamp_null_and_source_frame_coordinate_provenance(tmp_path):
    db = tmp_path / "timestamp-persistence.sqlite3"
    sessions = VideoSessionRepository(db); _create_session(sessions)
    _add(sessions, 1, None, "missing")
    row = sessions.detection_records("ts-session")[0]
    assert row["timestamp_seconds"] is None
    assert row["timestamp_status"] == "missing"
    assert row["timestamp_source"] == "unavailable"
    assert row["coordinate_space"] == "original_decoded_frame_pixels"


def test_api_processing_options_require_explicit_experimental_time_values():
    assert ProcessRequest(video_id="uploaded-id").sampling_mode == "frame_stride"
    with pytest.raises(ValueError, match="elapsed_interval_seconds"):
        ProcessRequest(video_id="uploaded-id", sampling_mode="elapsed_time")
    with pytest.raises(ValueError, match="Timestamp verification requires"):
        ProcessRequest(video_id="uploaded-id", verification_mode="timestamp")
    configured = ProcessRequest(
        video_id="uploaded-id", sampling_mode="elapsed_time",
        elapsed_interval_seconds=.25, verification_mode="timestamp",
        timestamp_min_observations=8,
        timestamp_verification_duration_seconds=1.5,
        timestamp_max_gap_seconds=.25,
    )
    assert configured.timestamp_max_gap_seconds == .25


def test_offline_comparison_runs_both_samplers_and_writes_three_reports(tmp_path):
    path = tmp_path / "constant_10fps.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10.0, (64, 48))
    assert writer.isOpened()
    for index in range(12):
        writer.write(np.full((48, 64, 3), index * 10, dtype=np.uint8))
    writer.release()

    class Detector:
        class_ids = {"smoke": 0, "fire": 1}
        confidence_threshold = .25

        def detect(self, frame, *, frame_number):
            return [{"category": "smoke", "confidence": .8,
                     "bbox": [1.0, 2.0, 15.0, 16.0], "frame_number": frame_number}]

    entry = ManifestEntry(path, False, True)
    clip = _run_clip(entry, Detector(), 1, frame_stride=2,
                     min_observations=2, verification_window_frames=10)
    report = build_report([entry], [clip], checkpoint=tmp_path / "checkpoint.pt",
                          class_ids=Detector.class_ids, confidence_threshold=.25,
                          frame_stride=2, min_observations=2,
                          verification_window_frames=10)
    paths = write_report(tmp_path / "reports", report)
    assert all(path.is_file() for path in paths)
    assert clip["frame_based"]["sampled_frames"] > 0
    assert clip["timestamp_based"]["sampled_frames"] > 0
    assert clip["frame_based"]["raw_detection_count"] == clip["frame_based"]["sampled_frames"]
    assert report["verification_comparison"]["timestamp_based"]["thresholds_validated"] is False
    assert "timestamp" in paths[0].read_text(encoding="utf-8")
    assert "Clip-level metrics" in paths[2].read_text(encoding="utf-8")
