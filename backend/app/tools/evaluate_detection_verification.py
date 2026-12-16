"""Offline evaluation of real fire/smoke detections and incident verification."""

import argparse
import csv
import json
import logging
import math
import sys
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

import cv2

from app.config import settings
from app.database.repository import IncidentRepository, VideoSessionRepository
from app.services.event_verifier import EventVerifier
from app.services.fire_smoke_detector import FireSmokeDetector
from app.services.tiled_inference import AdaptiveTiledInference
from app.services.video_profiler import VideoProfiler
from app.tools.evaluate_fire_smoke import CLASSES, ManifestEntry, PROJECT_ROOT, read_manifest

logger = logging.getLogger("detection_verification_evaluation")
SPLIT_DESCRIPTION = (
    "Frozen baseline: the original three-clip manifest.csv. The supplemental expanded_manifest.csv, "
    "FIRESENSE clips, and clips marked ambiguous are not included in this split."
)


def calculate_metrics(truth: Iterable[bool], predictions: Iterable[bool]) -> dict:
    """Compute clip-level binary metrics; return null when a ratio is undefined."""
    actual, predicted = list(truth), list(predictions)
    if len(actual) != len(predicted):
        raise ValueError("truth and predictions must have the same number of values")
    tp = sum(a and p for a, p in zip(actual, predicted))
    fp = sum(not a and p for a, p in zip(actual, predicted))
    tn = sum(not a and not p for a, p in zip(actual, predicted))
    fn = sum(a and not p for a, p in zip(actual, predicted))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    specificity = tn / (tn + fp) if tn + fp else None
    f1 = (2 * precision * recall / (precision + recall)
          if precision is not None and recall is not None and precision + recall else
          (0.0 if precision == 0 or recall == 0 else None))
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "precision": precision, "recall": recall,
            "specificity": specificity, "f1": f1}


def _clip_metrics(entries: list[ManifestEntry], clips: list[dict], prediction_field: str) -> dict:
    complete = [clip for clip in clips if clip["status"] == "complete"]
    complete_by_path = {clip["video_path"]: clip for clip in complete}
    metrics = {}
    for category in CLASSES:
        truth = [getattr(entry, f"{category}_present") for entry in entries
                 if str(entry.video_path) in complete_by_path]
        predictions = [complete_by_path[str(entry.video_path)][prediction_field][category]
                       for entry in entries if str(entry.video_path) in complete_by_path]
        total_positive = sum(getattr(entry, f"{category}_present") for entry in entries)
        metrics[category] = {
            "positive_clips_in_manifest": total_positive,
            "negative_clips_in_manifest": len(entries) - total_positive,
            "complete_clips_scored": len(complete),
            "positive_clips_scored": sum(truth),
            "negative_clips_scored": len(truth) - sum(truth),
            **calculate_metrics(truth, predictions),
        }
    return metrics


def _store_video_detections(sessions: VideoSessionRepository, session_id: str,
                            frame_detections: list[tuple[int, list[dict], float, str]],
                            decoded_frames: int, expected_frames: int) -> None:
    sessions.set_total_frames(session_id, expected_frames, datetime.now(timezone.utc).isoformat())
    counts = {"person": 0, "fire": 0, "smoke": 0}
    for frame_number, detections, timestamp_seconds, timestamp_source in frame_detections:
        for item in detections:
            if item["category"] in counts:
                counts[item["category"]] += 1
        progress = min(frame_number / expected_frames, 1.0) if expected_frames else 0.0
        sessions.record_frame(
            session_id, frame_number=frame_number, detections=detections,
            progress=progress, frames_processed=frame_number,
            person_detection_count=counts["person"], fire_detection_count=counts["fire"],
            smoke_detection_count=counts["smoke"],
            updated_at=datetime.now(timezone.utc).isoformat(),
            timestamp_seconds=timestamp_seconds, timestamp_source=timestamp_source,
        )
    # Record the full decoded count even though inference is sampled.
    sessions.set_total_frames(session_id, expected_frames or decoded_frames,
                              datetime.now(timezone.utc).isoformat())


def _save_annotated_example(frame, detections: list[dict], output_dir: Path,
                            clip_stem: str, mode: str, frame_number: int) -> Path:
    import re

    image = frame.copy()
    colors = {"fire": (0, 0, 255), "smoke": (0, 165, 255)}
    for detection in detections:
        category = detection["category"]
        if category not in colors:
            continue
        x1, y1, x2, y2 = [int(round(float(value))) for value in detection["bbox"]]
        color = colors[category]
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
        cv2.putText(image, f"{category} {float(detection['confidence']):.2f}",
                    (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    color, 2, cv2.LINE_AA)
    if not detections:
        cv2.putText(image, "No fire/smoke detections", (12, 28),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
    safe_stem = re.sub(r"[^A-Za-z0-9_.-]+", "_", clip_stem)
    destination = Path(output_dir) / safe_stem / f"{mode}_frame_{frame_number:06d}.jpg"
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(destination), image):
        raise OSError(f"Could not save annotated example frame: {destination}")
    return destination


def _run_clip(entry: ManifestEntry, index: int, sample_every_frames: int,
              detector: FireSmokeDetector, sessions: VideoSessionRepository,
              incidents: IncidentRepository, verifier: EventVerifier,
              inference_mode: str = "full-frame", tiled_inference: AdaptiveTiledInference | None = None,
              examples_dir: Path | None = None) -> dict:
    if inference_mode == "tiled" and tiled_inference is None:
        tiled_inference = AdaptiveTiledInference(detector)
    clip_started = time.perf_counter()
    session_id = f"offline-eval-{index}-{uuid.uuid5(uuid.NAMESPACE_URL, str(entry.video_path))}"
    now = datetime.now(timezone.utc).isoformat()
    sessions.create({
        "session_id": session_id, "source_filename": entry.video_path.name,
        "video_path": str(entry.video_path), "status": "processing",
        "created_at": now, "updated_at": now, "progress": 0.0, "last_detections": [],
    })

    capture = None
    declared = 0
    decoded = 0
    sampled = 0
    frame_detections: list[tuple[int, list[dict], float, str]] = []
    frame_timestamps: list[dict] = []
    frame_processing: list[dict] = []
    profile = None
    profiler = None
    reached_eof = False
    tile_count_total = 0
    frames_tiled = 0
    full_frame_fallback_frames = 0
    inference_units = 0
    example_path = None
    fallback_example = None
    status = "complete"
    error = None
    inference_error = None
    inference_seconds = 0.0
    try:
        capture = cv2.VideoCapture(str(entry.video_path))
        profiler = VideoProfiler(capture, entry.video_path)
        if not capture.isOpened():
            status = "unreadable"
            error = "OpenCV could not open the clip"
        else:
            declared = profiler.reported_frame_count
            sessions.set_total_frames(session_id, declared, datetime.now(timezone.utc).isoformat())
            while True:
                ok, frame = capture.read()
                if not ok:
                    reached_eof = True
                    break
                decoded += 1
                timestamp_seconds, timestamp_source = profiler.observe_frame(frame, decoded)
                sessions.record_frame_timestamp(session_id, decoded, timestamp_seconds, timestamp_source)
                frame_timestamps.append({"frame_number": decoded,
                                         "timestamp_seconds": timestamp_seconds,
                                         "timestamp_source": timestamp_source})
                if (decoded - 1) % sample_every_frames:
                    continue
                sampled += 1
                inference_started = time.perf_counter()
                try:
                    if inference_mode == "tiled":
                        if tiled_inference is None:
                            raise ValueError("Tiled mode requires AdaptiveTiledInference")
                        tile_result = tiled_inference.detect(frame, frame_number=decoded)
                        detections = tile_result["detections"]
                        tile_count = int(tile_result["tile_count"])
                        tile_coordinates = tile_result["tile_coordinates"]
                        used_tiling = bool(tile_result["used_tiling"])
                        inference_units += int(tile_result["inference_units"])
                        tile_count_total += tile_count
                        frames_tiled += int(used_tiling)
                        full_frame_fallback_frames += int(not used_tiling)
                    elif inference_mode == "full-frame":
                        detections = detector.detect(frame, frame_number=decoded)
                        tile_count = 0
                        tile_coordinates = []
                        used_tiling = False
                        inference_units += 1
                    else:
                        raise ValueError(f"Unsupported inference mode: {inference_mode}")
                except Exception as exc:
                    status = "inference_error"
                    inference_error = f"Inference failed at frame {decoded}: {exc}"
                    break
                finally:
                    inference_seconds += time.perf_counter() - inference_started
                for detection in detections:
                    detection.setdefault("timestamp_seconds", timestamp_seconds)
                frame_detections.append((decoded, detections, timestamp_seconds, timestamp_source))
                frame_processing.append({"frame_number": decoded,
                                         "timestamp_seconds": timestamp_seconds,
                                         "timestamp_source": timestamp_source,
                                         "tile_count": tile_count,
                                         "tile_coordinates": tile_coordinates,
                                         "used_tiling": used_tiling,
                                         "inference_units": tile_count if used_tiling else 1,
                                         "detection_count": len(detections)})
                if examples_dir is not None:
                    if fallback_example is None:
                        fallback_example = (frame.copy(), detections, decoded)
                    if detections and example_path is None:
                        example_path = _save_annotated_example(
                            frame, detections, examples_dir, entry.video_path.stem,
                            inference_mode, decoded,
                        )
            profile = profiler.snapshot(reached_eof=reached_eof)
            if status == "complete" and profile["incomplete"]:
                status = "incomplete"
                error = "; ".join(profile["decode_errors"])
            if status == "complete" and decoded == 0:
                status = "unreadable"
                error = "Clip opened but contained no decodable frames"
            elif status == "complete" and declared and decoded < declared:
                status = "incomplete"
                error = (f"Decoded {decoded} of {declared} frames reported by OpenCV; "
                         "possible truncation or container frame-count mismatch")
            if inference_error:
                error = inference_error
    except Exception as exc:
        status = "processing_error"
        error = f"Video processing failed after {decoded} decoded frames: {exc}"
    finally:
        if capture is not None:
            capture.release()
        if profile is None and capture is not None:
            try:
                profile = profiler.snapshot(reached_eof=reached_eof)
            except Exception:
                profile = None

    _store_video_detections(sessions, session_id, frame_detections, decoded, declared)
    if profile is not None:
        sessions.set_video_profile(session_id, profile, datetime.now(timezone.utc).isoformat())
    terminal_status = "completed" if status == "complete" else "failed"
    sessions.set_status(session_id, terminal_status, error=error,
                        updated_at=datetime.now(timezone.utc).isoformat(),
                        progress=1.0 if terminal_status == "completed" else None)

    # Even partial raw results are verified and reported, but incomplete clips are not
    # included in aggregate metrics.
    verification = verifier.verify(session_id, sessions.detection_records(session_id), incidents)
    incident_rows = [incident for incident, _created in verification]
    detection_records = sessions.detection_records(session_id)
    raw_counts = {category: sum(item["category"] == category for item in detection_records)
                  for category in CLASSES}
    incident_counts = {category: sum(row["category"] == category for row in incident_rows)
                       for category in CLASSES}
    raw_predictions = {category: raw_counts[category] > 0 for category in CLASSES}
    verified_predictions = {category: incident_counts[category] > 0 for category in CLASSES}
    confidence_ranges = {}
    for category in CLASSES:
        values = [float(item["confidence"]) for item in detection_records
                  if item["category"] == category]
        confidence_ranges[category] = {
            "min": min(values) if values else None,
            "max": max(values) if values else None,
        }
    if examples_dir is not None and example_path is None and fallback_example is not None:
        frame, detections, frame_number = fallback_example
        example_path = _save_annotated_example(
            frame, detections, examples_dir, entry.video_path.stem, inference_mode, frame_number
        )
    incident_details = []
    by_detection_id = {item["detection_id"]: item for item in detection_records}
    for incident in incident_rows:
        detection_ids = incidents.supporting_detection_ids(incident["incident_id"])
        supporting = [by_detection_id[item] for item in detection_ids if item in by_detection_id]
        incident_details.append({
            "incident_id": incident["incident_id"], "category": incident["category"],
            "confidence": incident["confidence"], "session_id": session_id,
            "evidence_reference": incident["evidence_reference"],
            "supporting_detection_ids": detection_ids,
            "supporting_frame_numbers": sorted({item["frame_number"] for item in supporting}),
        })

    return {
        "video_path": str(entry.video_path), "status": status, "error": error,
        "decoded_frames": decoded, "declared_frames": declared, "sampled_frames": sampled,
        "video_profile": profile,
        "frame_timestamps": frame_timestamps,
        "frame_processing": frame_processing,
        "tile_count": tile_count_total,
        "frames_tiled": frames_tiled,
        "full_frame_fallback_frames": full_frame_fallback_frames,
        "inference_units": inference_units,
        "annotated_example_path": str(example_path) if example_path else None,
        "inference_seconds": round(inference_seconds, 6),
        "processing_seconds": round(time.perf_counter() - clip_started, 6),
        "manifest_label": {"fire": entry.fire_present, "smoke": entry.smoke_present},
        "raw_detection_count": len(detection_records), "raw_detection_counts": raw_counts,
        "raw_predictions": raw_predictions,
        "verified_incident_count": len(incident_rows),
        "verified_incident_counts": incident_counts,
        "verified_predictions": verified_predictions,
        "confidence_ranges": confidence_ranges,
        "raw_detections": detection_records,
        "verified_incidents": incident_details,
    }


def build_report(entries: list[ManifestEntry], clips: list[dict], *, model_path: Path,
                 class_ids: dict[str, int], confidence_threshold: float,
                 sample_every_frames: int, min_support_frames: int,
                 verification_window_frames: int, inference_mode: str = "full-frame",
                 tile_size: int = 640, tile_overlap: float = 0.20,
                 duplicate_merge_iou: float = 0.55) -> dict:
    false_incidents = {
        category: [
            {"video_path": clip["video_path"],
             "incident_count": clip["verified_incident_counts"][category]}
            for clip in clips
            if not clip["manifest_label"][category] and clip["verified_incident_counts"][category]
        ]
        for category in CLASSES
    }
    missed_positive = {
        category: [clip["video_path"] for clip in clips
                   if clip["status"] == "complete" and clip["manifest_label"][category]
                   and not clip["verified_predictions"][category]]
        for category in CLASSES
    }
    max_sampled_frames_per_window = math.ceil(verification_window_frames / sample_every_frames)
    return {
        "schema_version": 1,
        "dataset_split": SPLIT_DESCRIPTION,
        "manifest_clip_count": len(entries),
        "evaluated_complete_clip_count": sum(clip["status"] == "complete" for clip in clips),
        "excluded_or_incomplete_clips": [
            {"video_path": clip["video_path"], "status": clip["status"], "error": clip["error"]}
            for clip in clips if clip["status"] != "complete"
        ],
        "model_path": str(model_path),
        "class_name_to_id": class_ids,
        "confidence_threshold": confidence_threshold,
        "inference_mode": inference_mode,
        "tiled_inference": {
            "tile_size_pixels": tile_size,
            "nominal_overlap_fraction": tile_overlap,
            "duplicate_merge_iou": duplicate_merge_iou,
            "activation_rule": "Only when both source frame dimensions exceed tile size; no upscaling.",
            "class_names_from_checkpoint": sorted(class_ids),
        },
        "sample_every_frames": sample_every_frames,
        "total_sampled_frames": sum(clip["sampled_frames"] for clip in clips),
        "total_processing_seconds": round(sum(clip.get("processing_seconds", 0.0) for clip in clips), 6),
        "total_inference_seconds": round(sum(clip.get("inference_seconds", 0.0) for clip in clips), 6),
        "total_tiles_processed": sum(clip.get("tile_count", 0) for clip in clips),
        "total_frames_tiled": sum(clip.get("frames_tiled", 0) for clip in clips),
        "total_full_frame_fallback_frames": sum(clip.get("full_frame_fallback_frames", 0) for clip in clips),
        "total_inference_units": sum(clip.get("inference_units", 0) for clip in clips),
        "sampling_convention": "Frame 1, then every N frames (one-based frame numbers)",
        "event_verification": {
            "min_distinct_frames": min_support_frames,
            "window_frames": verification_window_frames,
            "thresholds_validated": False,
            "max_sampled_frames_per_window": max_sampled_frames_per_window,
            "threshold_reachable_given_sampling": max_sampled_frames_per_window >= min_support_frames,
        },
        "raw_detection_metrics": _clip_metrics(entries, clips, "raw_predictions"),
        "verified_incident_metrics": _clip_metrics(entries, clips, "verified_predictions"),
        "raw_detection_counts": {
            category: sum(clip["raw_detection_counts"][category] for clip in clips)
            for category in CLASSES
        },
        "verified_incident_counts": {
            category: sum(clip["verified_incident_counts"][category] for clip in clips)
            for category in CLASSES
        },
        "false_incidents_on_negative_clips": false_incidents,
        "false_incident_counts_on_negative_clips": {
            category: sum(item["incident_count"] for item in values)
            for category, values in false_incidents.items()
        },
        "positive_clips_missed_by_event_verification": missed_positive,
        "positive_clip_miss_counts_after_event_verification": {
            category: len(paths) for category, paths in missed_positive.items()
        },
        "per_clip": clips,
        "limitations": [
            "Clip-level metrics use only clips decoded completely; incomplete and failed clips remain listed but are excluded.",
            "Frame-window settings are not validated and do not establish real-world accuracy.",
            "The manifest contains few independent clips; sampled frames are not independent evaluation samples.",
        ],
    }


def _format_metric(value):
    return "undefined" if value is None else f"{value:.3f}"


def render_markdown(report: dict) -> str:
    lines = [
        "# Detection and Event Verification Evaluation", "",
        f"- Split: {report['dataset_split']}",
        f"- Manifest clips: {report['manifest_clip_count']}; fully decoded/scored: {report['evaluated_complete_clip_count']}",
        f"- Model: `{report['model_path']}`",
        f"- Classes: `{report['class_name_to_id']}`",
        f"- Confidence threshold: {report['confidence_threshold']}",
        f"- Inference mode: {report.get('inference_mode', 'full-frame')}",
        f"- Sampling: frame 1, then every {report['sample_every_frames']} frames",
        f"- Tiles processed: {report.get('total_tiles_processed', 0)}; frames tiled: {report.get('total_frames_tiled', 0)}; "
        f"full-frame fallbacks: {report.get('total_full_frame_fallback_frames', 0)}",
        f"- Event verification: {report['event_verification']['min_distinct_frames']} distinct frames in a "
        f"{report['event_verification']['window_frames']}-frame window (not validated); "
        f"sampling can provide at most {report['event_verification']['max_sampled_frames_per_window']} "
        f"distinct frames/window, reachable: {report['event_verification']['threshold_reachable_given_sampling']}",
        f"- Total sampled frames: {report['total_sampled_frames']}",
        f"- Per-clip processing seconds (sum): {report['total_processing_seconds']:.3f}; "
        f"model inference seconds (sum): {report['total_inference_seconds']:.3f}",
        f"- Evaluation elapsed seconds: {report.get('evaluation_wall_seconds', 0.0):.3f}", "",
    ]
    for label, metric_key in (("Raw detector results", "raw_detection_metrics"),
                              ("Verified incident results", "verified_incident_metrics")):
        lines.extend([f"## {label}", "",
                      "| Class | Positive | Negative | TP | FP | FN | TN | Precision | Recall | Specificity | F1 |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for category, item in report[metric_key].items():
            lines.append(
                f"| {category} | {item['positive_clips_in_manifest']} | {item['negative_clips_in_manifest']} "
                f"| {item['tp']} | {item['fp']} | {item['fn']} | {item['tn']} "
                f"| {_format_metric(item['precision'])} | {_format_metric(item['recall'])} "
                f"| {_format_metric(item['specificity'])} | {_format_metric(item['f1'])} |"
            )
        lines.append("")
    lines.extend(["## Per-clip results", "",
                  "| Clip | Status | Resolution | FPS | Duration s | Decoded / sampled | Tiles | Fire / smoke detections | Fire / smoke incidents | Confidence ranges | Processing s | Example frame |",
                  "|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---|"])
    for clip in report["per_clip"]:
        label = clip["manifest_label"]
        raw = clip["raw_detection_counts"]
        verified = clip["verified_incident_counts"]
        profile = clip.get("video_profile") or {}
        resolution = f"{profile.get('width') or '?'}x{profile.get('height') or '?'}"
        ranges = "; ".join(
            f"{category}: " + (f"{values['min']:.3f}–{values['max']:.3f}" if values["min"] is not None else "none")
            for category, values in clip["confidence_ranges"].items()
        )
        lines.append(
            f"| `{clip['video_path']}` ({label['fire']}, {label['smoke']}) | {clip['status']} | {resolution} "
            f"| {profile.get('fps') or 'n/a'} | {profile.get('duration_seconds') or 'n/a'} "
            f"| {clip['decoded_frames']} / {clip['sampled_frames']} | {clip.get('tile_count', 0)} "
            f"| {raw['fire']} / {raw['smoke']} | {verified['fire']} / {verified['smoke']} "
            f"| {ranges} | {clip.get('processing_seconds', 0.0):.3f} "
            f"| {clip.get('annotated_example_path') or 'n/a'} |"
        )
    lines.extend(["", "## False incidents on negative clips", ""])
    for category, clips in report["false_incidents_on_negative_clips"].items():
        lines.append(f"- **{category}:** " + ("; ".join(
            f"`{item['video_path']}` ({item['incident_count']})" for item in clips) if clips else "none"))
    lines.extend(["", "## Positive clips missed after verification", ""])
    for category, clips in report["positive_clips_missed_by_event_verification"].items():
        lines.append(f"- **{category}:** " + ("; ".join(f"`{path}`" for path in clips) if clips else "none"))
    lines.extend(["", "## Incomplete or excluded clips", ""])
    if report["excluded_or_incomplete_clips"]:
        lines.extend(f"- `{item['video_path']}` — {item['status']}: {item['error']}"
                     for item in report["excluded_or_incomplete_clips"])
    else:
        lines.append("None.")
    lines.extend(["", "## Notes", ""])
    lines.extend(f"- {item}" for item in report["limitations"])
    lines.append("")
    return "\n".join(lines)


CSV_COLUMNS = [
    "video_path", "status", "error", "decoded_frames", "declared_frames", "sampled_frames",
    "width", "height", "fps", "duration_seconds", "codec_fourcc", "aspect_ratio", "orientation",
    "incomplete", "decode_errors", "tile_count", "frames_tiled", "full_frame_fallback_frames",
    "inference_units", "annotated_example_path", "inference_seconds", "processing_seconds",
    "fire_present", "smoke_present", "raw_fire_detections", "raw_smoke_detections",
    "verified_fire_incidents", "verified_smoke_incidents", "fire_confidence_min", "fire_confidence_max",
    "smoke_confidence_min", "smoke_confidence_max",
]


def write_report(output_dir: Path, report: dict) -> tuple[Path, Path, Path]:
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "detection_verification_evaluation.json"
    csv_path = output_dir / "detection_verification_evaluation.csv"
    markdown_path = output_dir / "detection_verification_evaluation.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for clip in report["per_clip"]:
            fire_range = clip["confidence_ranges"]["fire"]
            smoke_range = clip["confidence_ranges"]["smoke"]
            profile = clip.get("video_profile") or {}
            writer.writerow({
                "video_path": clip["video_path"], "status": clip["status"], "error": clip["error"] or "",
                "decoded_frames": clip["decoded_frames"], "declared_frames": clip["declared_frames"],
                "sampled_frames": clip["sampled_frames"],
                "width": profile.get("width"), "height": profile.get("height"),
                "fps": profile.get("fps"), "duration_seconds": profile.get("duration_seconds"),
                "codec_fourcc": profile.get("codec_fourcc"), "aspect_ratio": profile.get("aspect_ratio"),
                "orientation": profile.get("orientation"), "incomplete": profile.get("incomplete"),
                "decode_errors": "; ".join(profile.get("decode_errors", [])),
                "tile_count": clip.get("tile_count", 0), "frames_tiled": clip.get("frames_tiled", 0),
                "full_frame_fallback_frames": clip.get("full_frame_fallback_frames", 0),
                "inference_units": clip.get("inference_units", 0),
                "annotated_example_path": clip.get("annotated_example_path") or "",
                "inference_seconds": clip.get("inference_seconds", 0.0),
                "processing_seconds": clip.get("processing_seconds", 0.0),
                "fire_present": clip["manifest_label"]["fire"],
                "smoke_present": clip["manifest_label"]["smoke"],
                "raw_fire_detections": clip["raw_detection_counts"]["fire"],
                "raw_smoke_detections": clip["raw_detection_counts"]["smoke"],
                "verified_fire_incidents": clip["verified_incident_counts"]["fire"],
                "verified_smoke_incidents": clip["verified_incident_counts"]["smoke"],
                "fire_confidence_min": fire_range["min"], "fire_confidence_max": fire_range["max"],
                "smoke_confidence_min": smoke_range["min"], "smoke_confidence_max": smoke_range["max"],
            })
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, csv_path, markdown_path


def evaluate(manifest_path: Path, output_dir: Path, sample_every_frames: int = 5,
             inference_mode: str = "full-frame", tile_size: int = 640,
             tile_overlap: float = 0.20, duplicate_merge_iou: float = 0.55):
    evaluation_started = time.perf_counter()
    if sample_every_frames < 1:
        raise ValueError("sample_every_frames must be at least 1")
    if inference_mode not in {"full-frame", "tiled"}:
        raise ValueError("inference_mode must be full-frame or tiled")
    # Keep missing-but-labeled clips in the report as unreadable instead of dropping
    # them at manifest validation time. Labels and duplicate paths are still validated.
    entries = read_manifest(manifest_path, require_exists=False)
    model_path = Path(settings.fire_smoke_model_path)
    if not model_path.is_absolute():
        model_path = PROJECT_ROOT / model_path
    model_path = model_path.resolve()
    detector = FireSmokeDetector.load(
        model_path, input_size=settings.person_model_input_size,
        confidence_threshold=settings.fire_smoke_confidence_threshold,
    )
    verifier = EventVerifier(
        min_support_frames=settings.incident_verification_min_frames,
        window_frames=settings.incident_verification_window_frames,
    )
    tiled_inference = (AdaptiveTiledInference(detector, tile_size=tile_size,
                                              overlap=tile_overlap,
                                              merge_iou=duplicate_merge_iou)
                       if inference_mode == "tiled" else None)
    output_dir = Path(output_dir).expanduser().resolve()
    examples_dir = output_dir / "annotated_examples"

    # Separate temporary SQLite file prevents contact with configured/production DB.
    with tempfile.TemporaryDirectory(prefix="safety-camera-offline-eval-") as scratch:
        database_path = Path(scratch) / "offline-evaluation.sqlite3"
        incidents = IncidentRepository(database_path)
        sessions = VideoSessionRepository(database_path)
        clips = [_run_clip(entry, index, sample_every_frames, detector, sessions, incidents, verifier,
                           inference_mode=inference_mode, tiled_inference=tiled_inference,
                           examples_dir=examples_dir)
                 for index, entry in enumerate(entries, start=1)]
        report = build_report(
            entries, clips, model_path=model_path, class_ids=detector.class_ids,
            confidence_threshold=detector.confidence_threshold,
            sample_every_frames=sample_every_frames,
            min_support_frames=verifier.min_support_frames,
            verification_window_frames=verifier.window_frames,
            inference_mode=inference_mode, tile_size=tile_size,
            tile_overlap=tile_overlap, duplicate_merge_iou=duplicate_merge_iou,
        )
    report["evaluation_wall_seconds"] = round(time.perf_counter() - evaluation_started, 6)
    return write_report(output_dir, report)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--sample-every-frames", type=int, default=5,
                        help="Sample frame 1, then every N frames (default: 5)")
    parser.add_argument("--inference-mode", choices=("full-frame", "tiled", "both"),
                        default="full-frame",
                        help="Run full-frame or adaptive tiled inference; both writes isolated reports for each")
    parser.add_argument("--tile-size", type=int, default=640)
    parser.add_argument("--tile-overlap", type=float, default=0.20)
    parser.add_argument("--duplicate-merge-iou", type=float, default=0.55)
    args = parser.parse_args(argv)
    try:
        modes = ("full-frame", "tiled") if args.inference_mode == "both" else (args.inference_mode,)
        for mode in modes:
            destination = args.output_dir / mode.replace("-", "_") if len(modes) > 1 else args.output_dir
            outputs = evaluate(args.manifest, destination, args.sample_every_frames,
                               inference_mode=mode, tile_size=args.tile_size,
                               tile_overlap=args.tile_overlap,
                               duplicate_merge_iou=args.duplicate_merge_iou)
            print(f"{mode} JSON report: {outputs[0]}")
            print(f"{mode} CSV report: {outputs[1]}")
            print(f"{mode} Markdown report: {outputs[2]}")
    except Exception as exc:
        logger.exception("Detection and verification evaluation failed")
        print(f"Evaluation error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
