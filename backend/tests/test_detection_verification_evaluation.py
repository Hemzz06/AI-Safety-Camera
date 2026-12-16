import csv
import json

import pytest

from app.tools.evaluate_fire_smoke import ManifestEntry
from app.tools.evaluate_detection_verification import (
    _run_clip,
    build_report,
    calculate_metrics,
    write_report,
)
from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import EventVerifier
from app.tools.evaluate_fire_smoke import read_manifest


def test_calculate_metrics_returns_confusion_counts_and_ratios():
    metrics = calculate_metrics(
        [True, False, True, False],
        [True, True, False, False],
    )

    assert metrics == {
        "tp": 1, "fp": 1, "tn": 1, "fn": 1,
        "precision": 0.5, "recall": 0.5, "specificity": 0.5, "f1": 0.5,
    }


def test_calculate_metrics_marks_undefined_ratios_and_rejects_length_mismatch():
    metrics = calculate_metrics([True, True], [False, False])
    assert metrics["precision"] is None
    assert metrics["recall"] == 0.0
    assert metrics["specificity"] is None
    assert metrics["f1"] == 0.0
    with pytest.raises(ValueError, match="same number"):
        calculate_metrics([True], [])


def test_report_generation_writes_json_csv_markdown_and_lists_incomplete_clip(tmp_path):
    entries = [
        ManifestEntry(tmp_path / "positive.mp4", True, False),
        ManifestEntry(tmp_path / "negative.mp4", False, False),
        ManifestEntry(tmp_path / "truncated.mp4", False, True),
    ]
    clips = [
        {
            "video_path": str(entries[0].video_path), "status": "complete", "error": None,
            "decoded_frames": 30, "declared_frames": 30, "sampled_frames": 6,
            "manifest_label": {"fire": True, "smoke": False},
            "raw_detection_count": 2, "raw_detection_counts": {"fire": 2, "smoke": 0},
            "raw_predictions": {"fire": True, "smoke": False},
            "verified_incident_count": 1, "verified_incident_counts": {"fire": 1, "smoke": 0},
            "verified_predictions": {"fire": True, "smoke": False},
            "confidence_ranges": {
                "fire": {"min": 0.4, "max": 0.8}, "smoke": {"min": None, "max": None},
            },
            "raw_detections": [], "verified_incidents": [],
        },
        {
            "video_path": str(entries[1].video_path), "status": "complete", "error": None,
            "decoded_frames": 20, "declared_frames": 20, "sampled_frames": 4,
            "manifest_label": {"fire": False, "smoke": False},
            "raw_detection_count": 0, "raw_detection_counts": {"fire": 0, "smoke": 0},
            "raw_predictions": {"fire": False, "smoke": False},
            "verified_incident_count": 0, "verified_incident_counts": {"fire": 0, "smoke": 0},
            "verified_predictions": {"fire": False, "smoke": False},
            "confidence_ranges": {
                "fire": {"min": None, "max": None}, "smoke": {"min": None, "max": None},
            },
            "raw_detections": [], "verified_incidents": [],
        },
        {
            "video_path": str(entries[2].video_path), "status": "incomplete",
            "error": "Decoded 10 of 20 frames; possible truncation",
            "decoded_frames": 10, "declared_frames": 20, "sampled_frames": 2,
            "manifest_label": {"fire": False, "smoke": True},
            "raw_detection_count": 0, "raw_detection_counts": {"fire": 0, "smoke": 0},
            "raw_predictions": {"fire": False, "smoke": False},
            "verified_incident_count": 0, "verified_incident_counts": {"fire": 0, "smoke": 0},
            "verified_predictions": {"fire": False, "smoke": False},
            "confidence_ranges": {
                "fire": {"min": None, "max": None}, "smoke": {"min": None, "max": None},
            },
            "raw_detections": [], "verified_incidents": [],
        },
    ]
    report = build_report(
        entries, clips, model_path=tmp_path / "model.pt", class_ids={"fire": 1, "smoke": 0},
        confidence_threshold=0.25, sample_every_frames=5, min_support_frames=8,
        verification_window_frames=30,
    )

    json_path, csv_path, markdown_path = write_report(tmp_path / "reports", report)

    assert json.loads(json_path.read_text(encoding="utf-8"))["manifest_clip_count"] == 3
    with csv_path.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 3
    assert rows[-1]["status"] == "incomplete"
    markdown = markdown_path.read_text(encoding="utf-8")
    assert "Raw detector results" in markdown
    assert "Verified incident results" in markdown
    assert "possible truncation" in markdown
    assert "not validated" in markdown
    assert report["raw_detection_metrics"]["fire"]["tp"] == 1
    assert report["evaluated_complete_clip_count"] == 2
    assert report["false_incidents_on_negative_clips"]["fire"] == []
    assert report["event_verification"]["max_sampled_frames_per_window"] == 6
    assert report["event_verification"]["threshold_reachable_given_sampling"] is False
    assert report["total_sampled_frames"] == 12
    assert "Processing s" in markdown_path.read_text(encoding="utf-8")
    stride_two = build_report(
        entries, clips, model_path=tmp_path / "model.pt", class_ids={"fire": 1, "smoke": 0},
        confidence_threshold=0.25, sample_every_frames=2, min_support_frames=8,
        verification_window_frames=30,
    )
    stride_one = build_report(
        entries, clips, model_path=tmp_path / "model.pt", class_ids={"fire": 1, "smoke": 0},
        confidence_threshold=0.25, sample_every_frames=1, min_support_frames=8,
        verification_window_frames=30,
    )
    assert stride_two["event_verification"]["max_sampled_frames_per_window"] == 15
    assert stride_two["event_verification"]["threshold_reachable_given_sampling"] is True
    assert stride_one["event_verification"]["max_sampled_frames_per_window"] == 30


def test_missing_labeled_clip_is_reported_as_unreadable_not_dropped(tmp_path):
    missing_clip = tmp_path / "missing.mp4"
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        f"video_path,fire_present,smoke_present\n{missing_clip},false,true\n",
        encoding="utf-8",
    )
    entries = read_manifest(manifest, require_exists=False)
    sessions = VideoSessionRepository(tmp_path / "offline.sqlite3")
    incidents = IncidentRepository(tmp_path / "offline.sqlite3")

    result = _run_clip(entries[0], 1, 5, detector=None, sessions=sessions,
                       incidents=incidents, verifier=EventVerifier())

    assert result["status"] == "unreadable"
    assert "could not open" in result["error"].lower()
    assert result["manifest_label"] == {"fire": False, "smoke": True}
    assert result["raw_detection_count"] == 0
