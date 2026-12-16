"""Compare existing frame policies with PTS-derived sampling/verification offline."""

from __future__ import annotations

import argparse
import csv
import json
import logging
import statistics
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2

from app.config import settings
from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import EventVerifier, TimestampEventVerifier
from app.services.fire_smoke_detector import FireSmokeDetector
from app.services.timestamp_sampling import TimestampAwareSampler
from app.services.video_profiler import VideoProfiler
from app.tools.evaluate_detection_verification import calculate_metrics
from app.tools.evaluate_fire_smoke import CLASSES, ManifestEntry, PROJECT_ROOT, read_manifest

logger = logging.getLogger("timestamp_pipeline_evaluation")


def _timestamp_pass(video_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    capture = cv2.VideoCapture(str(video_path))
    profiler = VideoProfiler(capture, video_path)
    rows: list[dict[str, Any]] = []
    reached_eof = False
    error = None
    try:
        if not capture.isOpened():
            raise OSError("OpenCV could not open the video")
        frame_number = 0
        while True:
            ok, frame = capture.read()
            if not ok:
                reached_eof = True
                break
            frame_number += 1
            rows.append(profiler.observe_frame_record(frame, frame_number))
    except Exception as exc:
        error = str(exc)
    finally:
        capture.release()
    profile = profiler.snapshot(reached_eof=reached_eof, decode_error=error)
    return profile, rows


def _derive_time_policy(timestamps: list[dict[str, Any]], *, frame_stride: int,
                        verification_window_frames: int,
                        nominal_fps: float | None = None) -> dict[str, float | int | None]:
    positive_steps = [right["timestamp_seconds"] - left["timestamp_seconds"]
                      for left, right in zip(timestamps, timestamps[1:])
                      if right["frame_number"] == left["frame_number"] + 1
                      and left["timestamp_seconds"] is not None
                      and right["timestamp_seconds"] is not None
                      and left["timestamp_status"] in {"first", "monotonic"}
                      and right["timestamp_status"] == "monotonic"
                      and right["timestamp_seconds"] > left["timestamp_seconds"]]
    if not positive_steps:
        return {"median_pts_step_seconds": None, "elapsed_sample_interval_seconds": None,
                "verification_duration_seconds": None, "maximum_gap_seconds": None,
                "consolidation_gap_seconds": None, "large_pts_gap_threshold_seconds": None}
    observed_median_step = statistics.median(positive_steps)
    median_step = (1.0 / nominal_fps if nominal_fps and nominal_fps > 0
                   else observed_median_step)
    elapsed_interval = median_step * frame_stride
    verification_duration = median_step * verification_window_frames
    # These values directly reuse the existing frame-stride and frame-window settings.
    return {"median_pts_step_seconds": median_step,
            "observed_median_positive_pts_step_seconds": observed_median_step,
            "interval_basis": "reported_fps" if nominal_fps and nominal_fps > 0 else "median_positive_pts_step_fallback",
            "elapsed_sample_interval_seconds": elapsed_interval,
            "verification_duration_seconds": verification_duration,
            "maximum_gap_seconds": elapsed_interval,
            "consolidation_gap_seconds": elapsed_interval,
            "large_pts_gap_threshold_seconds": (1.0 / nominal_fps if nominal_fps and nominal_fps > 0
                                                else observed_median_step)}


def _max_observations_in_time_window(sampler: TimestampAwareSampler,
                                    window_seconds: float | None) -> int | None:
    if window_seconds is None:
        return None
    selected = [item for item in sampler.decisions
                if item["selected"] and item["timestamp_seconds"] is not None
                and item["timestamp_status"] in {"first", "monotonic"}]
    times = [float(item["timestamp_seconds"]) for item in selected]
    maximum = left = 0
    for right, timestamp in enumerate(times):
        while timestamp - times[left] >= window_seconds:
            left += 1
        maximum = max(maximum, right - left + 1)
    return maximum


def _run_clip(entry: ManifestEntry, detector: FireSmokeDetector, index: int, *,
              frame_stride: int, min_observations: int,
              verification_window_frames: int) -> dict[str, Any]:
    started = time.perf_counter()
    profile, timestamp_rows = _timestamp_pass(entry.video_path)
    policy = _derive_time_policy(timestamp_rows, frame_stride=frame_stride,
                                 verification_window_frames=verification_window_frames,
                                 nominal_fps=profile.get("fps"))
    session_id = f"temporal-eval-{index}-{uuid.uuid5(uuid.NAMESPACE_URL, str(entry.video_path))}"
    inference_modes = {}
    for sampling_mode in ("frame_stride", "elapsed_time"):
        capture = cv2.VideoCapture(str(entry.video_path))
        now = datetime.now(timezone.utc).isoformat()
        with tempfile.TemporaryDirectory(prefix="safety-camera-temporal-eval-") as scratch:
            db_path = Path(scratch) / "temporary.sqlite3"
            sessions = VideoSessionRepository(db_path)
            incidents = IncidentRepository(db_path)
            sessions.create({"session_id": session_id, "source_filename": entry.video_path.name,
                             "video_path": str(entry.video_path), "status": "processing",
                             "created_at": now, "updated_at": now, "progress": 0,
                             "last_detections": []})
            elapsed = (policy["elapsed_sample_interval_seconds"]
                       if sampling_mode == "elapsed_time" else None)
            sampler = TimestampAwareSampler(
                frame_stride=frame_stride,
                elapsed_interval_seconds=elapsed,
                large_gap_threshold_seconds=policy["large_pts_gap_threshold_seconds"],
            )
            frame_number = 0
            decoded = sampled = 0
            detections_by_mode: list[dict[str, Any]] = []
            counts = {category: 0 for category in CLASSES}
            inference_seconds = 0.0
            decode_error = None
            try:
                if not capture.isOpened():
                    raise OSError("OpenCV could not reopen video for inference")
                while True:
                    ok, frame = capture.read()
                    if not ok:
                        break
                    decoded += 1
                    frame_number += 1
                    timestamp = timestamp_rows[frame_number - 1]
                    should_sample = sampler.observe(frame_number, timestamp)
                    current = []
                    if should_sample:
                        inference_started = time.perf_counter()
                        current = detector.detect(frame, frame_number=frame_number)
                        inference_seconds += time.perf_counter() - inference_started
                        sampled += 1
                        for detection in current:
                            detection.update({
                                "timestamp_seconds": timestamp["timestamp_seconds"],
                                "timestamp_source": timestamp["timestamp_source"],
                                "timestamp_status": timestamp["timestamp_status"],
                                "timestamp_value_text": timestamp["timestamp_value_text"],
                                "coordinate_space": "original_decoded_frame_pixels",
                            })
                            if detection["category"] in counts:
                                counts[detection["category"]] += 1
                    detections_by_mode.extend(current)
                    sessions.record_frame(
                        session_id, frame_number=frame_number, detections=current,
                        progress=min(frame_number / (profile["reported_frame_count"] or decoded), 1.0),
                        frames_processed=frame_number,
                        person_detection_count=0, fire_detection_count=counts["fire"],
                        smoke_detection_count=counts["smoke"], updated_at=datetime.now(timezone.utc).isoformat(),
                        timestamp_seconds=timestamp["timestamp_seconds"],
                        timestamp_source=timestamp["timestamp_source"],
                        timestamp_status=timestamp["timestamp_status"],
                        timestamp_value_text=timestamp["timestamp_value_text"],
                    )
            except Exception as exc:
                decode_error = str(exc)
            finally:
                capture.release()
            sessions.set_video_profile(session_id, profile, datetime.now(timezone.utc).isoformat())
            status = "complete"
            if decode_error:
                status = "failed"
            elif decoded == 0:
                status, decode_error = "unreadable", "Clip opened but contained no decodable frames"
            elif profile.get("incomplete"):
                status, decode_error = "incomplete", "; ".join(profile.get("decode_errors", []))
            sessions.set_status(session_id, "completed" if status == "complete" else "failed",
                                error=decode_error, updated_at=datetime.now(timezone.utc).isoformat(),
                                progress=1.0 if status == "complete" else None)

            raw = sessions.detection_records(session_id)
            frame_verifier = EventVerifier(min_support_frames=min_observations,
                                           window_frames=verification_window_frames)
            frame_verified = frame_verifier.verify(session_id, raw, incidents)
            timestamp_verified = []
            if policy["verification_duration_seconds"] is not None:
                temporal_verifier = TimestampEventVerifier(
                    min_observations=min_observations,
                    verification_duration_seconds=float(policy["verification_duration_seconds"]),
                    max_gap_seconds=float(policy["maximum_gap_seconds"]),
                    consolidation_gap_seconds=float(policy["consolidation_gap_seconds"]),
                )
                timestamp_verified = temporal_verifier.verify(session_id, raw, incidents)
            inference_modes[sampling_mode] = {
                "status": status,
                "error": decode_error,
                "sampling": sampler.summary(),
                "max_timestamp_observations_in_window": _max_observations_in_time_window(
                    sampler, policy["verification_duration_seconds"]),
                "timestamp_verification_threshold_reachable": (
                    _max_observations_in_time_window(sampler, policy["verification_duration_seconds"])
                    or 0) >= min_observations,
                "sampled_frames": sampled,
                "raw_detection_counts": counts,
                "raw_detection_count": len(raw),
                "raw_detections": raw,
                "confidence_ranges": {
                    category: {
                        "min": min((item["confidence"] for item in raw if item["category"] == category), default=None),
                        "max": max((item["confidence"] for item in raw if item["category"] == category), default=None),
                    } for category in CLASSES
                },
                "frame_verified_incidents": _incident_details(frame_verified, incidents),
                "timestamp_verified_incidents": _incident_details(timestamp_verified, incidents),
                "inference_seconds": inference_seconds,
            }
    return {
        "video_path": str(entry.video_path),
        "manifest_label": {"fire": entry.fire_present, "smoke": entry.smoke_present},
        "video_profile": profile,
        "timestamp_rows": timestamp_rows,
        "derived_time_policy": policy,
        "decoded_frames": profile["decoded_frame_count"],
        "frame_based": inference_modes["frame_stride"],
        "timestamp_based": inference_modes["elapsed_time"],
        "processing_seconds": time.perf_counter() - started,
    }


def _incident_details(verified: list[tuple[dict, bool]], incidents: IncidentRepository) -> list[dict[str, Any]]:
    result = []
    for incident, _created in verified:
        result.append({"incident_id": incident["incident_id"],
                       "category": incident["category"],
                       "evidence_reference": incident["evidence_reference"],
                       "supporting_detection_ids": incidents.supporting_detection_ids(incident["incident_id"])})
    return result


def build_report(entries: list[ManifestEntry], clips: list[dict[str, Any]], *,
                 checkpoint: Path, class_ids: dict[str, int], confidence_threshold: float, frame_stride: int,
                 min_observations: int, verification_window_frames: int) -> dict[str, Any]:
    modes = {
        "frame_stride_plus_frame_verifier": ("frame_based", "frame_verified_incidents"),
        "frame_stride_plus_timestamp_verifier": ("frame_based", "timestamp_verified_incidents"),
        "elapsed_time_plus_frame_verifier": ("timestamp_based", "frame_verified_incidents"),
        "elapsed_time_plus_timestamp_verifier": ("timestamp_based", "timestamp_verified_incidents"),
    }
    metrics = {}
    for combination, (sampling_field, incident_field) in modes.items():
        complete = [clip for clip in clips if clip[sampling_field]["status"] == "complete"]
        metrics[combination] = {}
        for category in CLASSES:
            truth = [clip["manifest_label"][category] for clip in complete]
            predicted = [any(item["category"] == category for item in clip[sampling_field][incident_field])
                         for clip in complete]
            metrics[combination][category] = calculate_metrics(truth, predicted)
    raw_metrics = {}
    for sampling_field in ("frame_based", "timestamp_based"):
        complete = [clip for clip in clips if clip[sampling_field]["status"] == "complete"]
        raw_metrics[sampling_field] = {}
        for category in CLASSES:
            truth = [clip["manifest_label"][category] for clip in complete]
            predicted = [clip[sampling_field]["raw_detection_counts"][category] > 0
                         for clip in complete]
            raw_metrics[sampling_field][category] = calculate_metrics(truth, predicted)
    return {
        "schema_version": 1,
        "dataset_split": "Original frozen three-clip manifest; labels read only.",
        "checkpoint": str(checkpoint),
        "class_name_to_id": class_ids,
        "confidence_threshold": confidence_threshold,
        "sampling_comparison": {
            "frame_based": f"Frame 1 and every {frame_stride} decoded frames.",
            "timestamp_based": (f"Every {frame_stride} times each clip's median positive PTS step; "
                                "first valid PTS is the sampling origin."),
            "missing_duplicate_non_monotonic": "Not sampled in elapsed-time mode; breaks sampling clock. Frame mode retains stride behavior.",
            "large_gap_definition": "Adjacent valid decoded PTS delta greater than the per-clip elapsed sampling interval.",
        },
        "verification_comparison": {
            "frame_based": {"minimum_distinct_frames": min_observations,
                             "window_frames": verification_window_frames,
                             "production_default_unchanged": True},
            "timestamp_based": {
                "minimum_distinct_observations": min_observations,
                "verification_window_seconds": "per clip: median positive PTS step * existing window_frames",
                "maximum_observation_gap_seconds": "per clip: median positive PTS step * existing frame_stride",
                "event_consolidation_gap_seconds": "same per-clip maximum observation gap",
                "discontinuities": "Missing, duplicate, non-monotonic or over-maximum-gap timestamps split tracks.",
                "thresholds_validated": False,
            },
        },
        "per_clip_metrics": metrics,
        "raw_detection_metrics_by_sampling": raw_metrics,
        "per_clip": clips,
    }


def write_report(output_dir: Path, report: dict[str, Any]) -> tuple[Path, Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "timestamp_pipeline_comparison.json"
    csv_path = output_dir / "timestamp_pipeline_comparison.csv"
    md_path = output_dir / "timestamp_pipeline_comparison.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    fields = ["video_path", "fire_present", "smoke_present", "width", "height", "fps",
              "duration_seconds", "decoded_frames", "median_pts_step_seconds",
              "elapsed_sample_interval_seconds", "frame_sampled", "elapsed_sampled",
              "frame_skipped_intervals_json", "elapsed_skipped_intervals_json",
              "frame_large_pts_gaps_json", "elapsed_large_pts_gaps_json",
              "frame_max_temporal_observations", "elapsed_max_temporal_observations",
              "timestamp_verifier_reachable_frame_sampling", "timestamp_verifier_reachable_elapsed_sampling",
              "frame_raw_fire", "frame_raw_smoke", "elapsed_raw_fire", "elapsed_raw_smoke",
              "frame_verified_fire", "frame_verified_smoke", "timestamp_verified_fire",
              "timestamp_verified_smoke", "frame_inference_seconds", "elapsed_inference_seconds",
              "processing_seconds"]
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields); writer.writeheader()
        for clip in report["per_clip"]:
            profile=clip["video_profile"]; frame=clip["frame_based"]; elapsed=clip["timestamp_based"]
            policy=clip["derived_time_policy"]
            writer.writerow({
                "video_path":clip["video_path"], "fire_present":clip["manifest_label"]["fire"],
                "smoke_present":clip["manifest_label"]["smoke"], "width":profile.get("width"),
                "height":profile.get("height"), "fps":profile.get("fps"),
                "duration_seconds":profile.get("duration_seconds"), "decoded_frames":clip["decoded_frames"],
                "median_pts_step_seconds":policy["median_pts_step_seconds"],
                "elapsed_sample_interval_seconds":policy["elapsed_sample_interval_seconds"],
                "frame_sampled":frame["sampled_frames"], "elapsed_sampled":elapsed["sampled_frames"],
                "frame_skipped_intervals_json":json.dumps(frame["sampling"]["skipped_frame_intervals"]),
                "elapsed_skipped_intervals_json":json.dumps(elapsed["sampling"]["skipped_frame_intervals"]),
                "frame_large_pts_gaps_json":json.dumps(frame["sampling"]["large_pts_gaps"]),
                "elapsed_large_pts_gaps_json":json.dumps(elapsed["sampling"]["large_pts_gaps"]),
                "frame_max_temporal_observations":frame["max_timestamp_observations_in_window"],
                "elapsed_max_temporal_observations":elapsed["max_timestamp_observations_in_window"],
                "timestamp_verifier_reachable_frame_sampling":frame["timestamp_verification_threshold_reachable"],
                "timestamp_verifier_reachable_elapsed_sampling":elapsed["timestamp_verification_threshold_reachable"],
                "frame_raw_fire":frame["raw_detection_counts"]["fire"],
                "frame_raw_smoke":frame["raw_detection_counts"]["smoke"],
                "elapsed_raw_fire":elapsed["raw_detection_counts"]["fire"],
                "elapsed_raw_smoke":elapsed["raw_detection_counts"]["smoke"],
                "frame_verified_fire":sum(i["category"]=="fire" for i in frame["frame_verified_incidents"]),
                "frame_verified_smoke":sum(i["category"]=="smoke" for i in frame["frame_verified_incidents"]),
                "timestamp_verified_fire":sum(i["category"]=="fire" for i in elapsed["timestamp_verified_incidents"]),
                "timestamp_verified_smoke":sum(i["category"]=="smoke" for i in elapsed["timestamp_verified_incidents"]),
                "frame_inference_seconds":frame["inference_seconds"],
                "elapsed_inference_seconds":elapsed["inference_seconds"],
                "processing_seconds":clip["processing_seconds"],
            })
    lines=["# Timestamp-aware sampling and verification comparison","",
           f"- Checkpoint: `{report['checkpoint']}`",
           f"- Confidence threshold: {report['confidence_threshold']}",
           f"- Sampling: {report['sampling_comparison']['frame_based']} vs {report['sampling_comparison']['timestamp_based']}",
           f"- Frame verifier: {report['verification_comparison']['frame_based']['minimum_distinct_frames']} frames in {report['verification_comparison']['frame_based']['window_frames']} frames (existing policy).",
           f"- Timestamp verifier: {report['verification_comparison']['timestamp_based']['minimum_distinct_observations']} observations; per-clip window and gap values are derived from observed PTS and existing frame defaults; not validated.",
           "- No source videos, model weights, thresholds, frozen labels, or production database rows were changed.","",
           "## Clip-level comparison","",
           "| Clip | Actual size | Decoded | Frame samples | Elapsed samples | Raw fire/smoke (frame) | Raw fire/smoke (elapsed) | Incidents: frame verifier (frame/elapsed) | Incidents: timestamp verifier (frame/elapsed) | Max timestamp observations/window (frame/elapsed) | Derived window / max gap (s) |", 
           "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for clip in report["per_clip"]:
        f=clip["frame_based"]; t=clip["timestamp_based"]; p=clip["video_profile"]; d=clip["derived_time_policy"]
        f_inc=lambda obj,cat: sum(i["category"]==cat for i in obj)
        lines.append(f"| `{Path(clip['video_path']).name}` | {p.get('width')}x{p.get('height')} | {clip['decoded_frames']} | {f['sampled_frames']} | {t['sampled_frames']} | {f['raw_detection_counts']['fire']}/{f['raw_detection_counts']['smoke']} | {t['raw_detection_counts']['fire']}/{t['raw_detection_counts']['smoke']} | {f_inc(f['frame_verified_incidents'],'fire')}/{f_inc(f['frame_verified_incidents'],'smoke')} / {f_inc(t['frame_verified_incidents'],'fire')}/{f_inc(t['frame_verified_incidents'],'smoke')} | {f_inc(f['timestamp_verified_incidents'],'fire')}/{f_inc(f['timestamp_verified_incidents'],'smoke')} / {f_inc(t['timestamp_verified_incidents'],'fire')}/{f_inc(t['timestamp_verified_incidents'],'smoke')} | {f['max_timestamp_observations_in_window']}/{t['max_timestamp_observations_in_window']} | {d['verification_duration_seconds']} / {d['maximum_gap_seconds']} |")
    lines += ["", "## Raw detector metrics by sampling policy","", "| Sampling | Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |","|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for sampling, values in report["raw_detection_metrics_by_sampling"].items():
        for category, metric in values.items():
            lines.append(f"| {sampling} | {category} | {metric['tp']} | {metric['fp']} | {metric['tn']} | {metric['fn']} | {_fmt(metric['precision'])} | {_fmt(metric['recall'])} | {_fmt(metric['specificity'])} | {_fmt(metric['f1'])} |")
    lines += ["", "## Clip-level metrics by verifier","", "Metrics use clips as independent units; this three-clip split is exploratory only.",""]
    for combo, values in report["per_clip_metrics"].items():
        lines += [f"### {combo}","", "| Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for category, metric in values.items():
            lines.append(f"| {category} | {metric['tp']} | {metric['fp']} | {metric['tn']} | {metric['fn']} | {_fmt(metric['precision'])} | {_fmt(metric['recall'])} | {_fmt(metric['specificity'])} | {_fmt(metric['f1'])} |")
        lines.append("")
    lines += ["## Timestamp anomaly handling","", 
              "Per-frame raw timestamp values, provenance, status, sampled frame numbers, skipped intervals, large PTS gaps, and raw detections are in JSON. Frame numbers are one-based decoded-frame indices; bounding boxes are in original decoded-frame pixels. Missing timestamps are null and are not reconstructed from FPS. Duplicate/non-monotonic timestamps are retained as records but break timestamp-sampling/verifier tracks. No missing frames are synthesized.","",
              "The experimental event consolidator joins consecutive qualifying windows of the same category only when their PTS gap is within the derived maximum-gap setting. All underlying raw detections remain persisted and linked as evidence. Existing production frame-based verification remains available and is not replaced."]
    md_path.write_text("\n".join(lines)+"\n",encoding="utf-8")
    return json_path,csv_path,md_path


def _fmt(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.3f}"


def evaluate(manifest_path: Path, output_dir: Path, *, frame_stride: int = 5,
             min_observations: int | None = None,
             verification_window_frames: int | None = None) -> tuple[Path, Path, Path]:
    if frame_stride < 1:
        raise ValueError("frame_stride must be at least 1")
    min_observations = min_observations or settings.incident_verification_min_frames
    verification_window_frames = verification_window_frames or settings.incident_verification_window_frames
    entries = read_manifest(manifest_path, require_exists=False)
    checkpoint = Path(settings.fire_smoke_model_path)
    if not checkpoint.is_absolute():
        checkpoint = PROJECT_ROOT / checkpoint
    checkpoint = checkpoint.resolve()
    detector = FireSmokeDetector.load(checkpoint, input_size=settings.person_model_input_size,
                                     confidence_threshold=settings.fire_smoke_confidence_threshold)
    clips = [_run_clip(entry, detector, index, frame_stride=frame_stride,
                       min_observations=min_observations,
                       verification_window_frames=verification_window_frames)
             for index, entry in enumerate(entries, start=1)]
    report = build_report(entries, clips, checkpoint=checkpoint, class_ids=detector.class_ids,
                          confidence_threshold=detector.confidence_threshold,
                          frame_stride=frame_stride, min_observations=min_observations,
                          verification_window_frames=verification_window_frames)
    return write_report(Path(output_dir).expanduser().resolve(), report)


def main(argv: list[str] | None = None) -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",required=True,type=Path)
    parser.add_argument("--output-dir",required=True,type=Path)
    parser.add_argument("--frame-stride",type=int,default=5)
    parser.add_argument("--min-observations",type=int,
                        help="Defaults to existing configured frame verifier minimum; no new threshold is chosen.")
    parser.add_argument("--verification-window-frames",type=int,
                        help="Per-clip timestamp window derives from this existing frame policy.")
    args=parser.parse_args(argv)
    try:
        outputs=evaluate(args.manifest,args.output_dir,frame_stride=args.frame_stride,
                         min_observations=args.min_observations,
                         verification_window_frames=args.verification_window_frames)
    except (OSError,ValueError,RuntimeError) as exc:
        logger.error("Timestamp pipeline comparison failed: %s",exc)
        return 1
    print(f"JSON report: {outputs[0]}")
    print(f"CSV report: {outputs[1]}")
    print(f"Markdown report: {outputs[2]}")
    return 0


if __name__=="__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
