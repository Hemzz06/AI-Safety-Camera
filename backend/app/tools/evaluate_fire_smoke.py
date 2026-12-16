"""Evaluate clip-level fire/smoke predictions from a labeled CSV manifest.

This is an opt-in CLI and is not imported by API startup. It reuses the production
FireSmokeDetector so inference uses the configured checkpoint and confidence threshold.
"""

import argparse
import csv
import json
import logging
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import cv2

from app.config import settings
from app.services.fire_smoke_detector import FireSmokeDetector

CLASSES = ("fire", "smoke")
REQUIRED_COLUMNS = ("video_path", "fire_present", "smoke_present")
PROJECT_ROOT = Path(__file__).resolve().parents[3]
logger = logging.getLogger("fire_smoke_evaluation")


@dataclass(frozen=True)
class ManifestEntry:
    video_path: Path
    fire_present: bool
    smoke_present: bool


def read_manifest(manifest_path: Path, *, require_exists: bool = True) -> list[ManifestEntry]:
    """Read and validate the manifest; optionally preserve missing clips for reporting."""
    manifest_path = Path(manifest_path).expanduser().resolve()
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Manifest does not exist: {manifest_path}")

    entries: list[ManifestEntry] = []
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames is None:
            raise ValueError("Manifest is empty; expected columns: " + ", ".join(REQUIRED_COLUMNS))
        missing = [column for column in REQUIRED_COLUMNS if column not in reader.fieldnames]
        if missing:
            raise ValueError(f"Manifest is missing required columns: {', '.join(missing)}")

        seen_paths: dict[str, int] = {}
        for row_number, row in enumerate(reader, start=2):
            raw_path = (row.get("video_path") or "").strip()
            if not raw_path:
                raise ValueError(f"Manifest row {row_number}: missing required field 'video_path'")
            video_path = Path(raw_path).expanduser()
            if not video_path.is_absolute():
                video_path = manifest_path.parent / video_path
            video_path = video_path.resolve()
            if require_exists and not video_path.is_file():
                raise FileNotFoundError(f"Manifest row {row_number}: video file does not exist: {video_path}")
            normalized_path = str(video_path).casefold()
            if normalized_path in seen_paths:
                raise ValueError(
                    f"Manifest row {row_number}: duplicate video clip '{video_path}' "
                    f"(already listed in row {seen_paths[normalized_path]})"
                )
            seen_paths[normalized_path] = row_number

            labels: dict[str, bool] = {}
            for class_name in CLASSES:
                column = f"{class_name}_present"
                raw_label = (row.get(column) or "").strip()
                if not raw_label:
                    raise ValueError(f"Manifest row {row_number}: missing required field '{column}'")
                if raw_label not in {"true", "false"}:
                    raise ValueError(
                        f"Manifest row {row_number}: {column} must be exactly true or false; got {raw_label!r}"
                    )
                labels[class_name] = raw_label == "true"
            entries.append(ManifestEntry(video_path, labels["fire"], labels["smoke"]))

    if not entries:
        raise ValueError("Manifest contains no video rows")
    return entries


def calculate_metrics(truth: Iterable[bool], predictions: Iterable[bool]) -> dict[str, int | float | None]:
    """Calculate binary clip-level metrics; undefined ratios are represented as null."""
    truth_values, prediction_values = list(truth), list(predictions)
    if len(truth_values) != len(prediction_values):
        raise ValueError("truth and predictions must have the same number of values")
    tp = sum(actual and predicted for actual, predicted in zip(truth_values, prediction_values))
    fp = sum(not actual and predicted for actual, predicted in zip(truth_values, prediction_values))
    tn = sum(not actual and not predicted for actual, predicted in zip(truth_values, prediction_values))
    fn = sum(actual and not predicted for actual, predicted in zip(truth_values, prediction_values))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = (2 * precision * recall / (precision + recall)) if precision is not None and recall is not None and precision + recall else (0.0 if precision == 0 or recall == 0 else None)
    return {"tp": tp, "fp": fp, "tn": tn, "fn": fn,
            "precision": precision, "recall": recall, "f1": f1}


def predict_video(detector: FireSmokeDetector, video_path: Path, sample_every_frames: int) -> dict:
    """Run the existing detector on frame 1, then every sample stride; preserve raw results."""
    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Could not open video: {video_path}")

    detections: list[dict] = []
    sampled_frames = 0
    decoded_frames = 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            decoded_frames += 1
            if (decoded_frames - 1) % sample_every_frames:
                continue
            sampled_frames += 1
            detections.extend(detector.detect(frame, frame_number=decoded_frames))
    finally:
        capture.release()

    if decoded_frames == 0:
        raise RuntimeError(f"Video contains no decodable frames: {video_path}")
    predictions = {name: any(item["category"] == name for item in detections) for name in CLASSES}
    return {
        "decoded_frames": decoded_frames,
        "sampled_frames": sampled_frames,
        "predictions": predictions,
        "detections": detections,
    }


def build_report(entries: list[ManifestEntry], results: list[dict], threshold: float,
                 sample_every_frames: int, model_path: Path) -> tuple[dict, list[str]]:
    metrics = {}
    warnings = []
    for name in CLASSES:
        truth = [getattr(entry, f"{name}_present") for entry in entries]
        predictions = [result["predictions"][name] for result in results]
        metrics[name] = calculate_metrics(truth, predictions)
        positives, negatives = sum(truth), len(truth) - sum(truth)
        if positives == 0:
            warnings.append(f"No positive {name} clips are labeled; recall and F1 may be undefined.")
        if negatives == 0:
            warnings.append(f"No negative {name} clips are labeled; specificity cannot be assessed.")

    videos = []
    false_positive_clips = []
    for entry, result in zip(entries, results):
        record = {
            "video_path": str(entry.video_path),
            "ground_truth": {"fire": entry.fire_present, "smoke": entry.smoke_present},
            **result,
        }
        videos.append(record)
        false_positive_classes = [
            name for name in CLASSES
            if not record["ground_truth"][name] and record["predictions"][name]
        ]
        if false_positive_classes:
            false_positive_clips.append({"video_path": record["video_path"], "classes": false_positive_classes})

    report = {
        "model_path": str(model_path),
        "confidence_threshold": threshold,
        "sample_every_frames": sample_every_frames,
        "clip_count": len(videos),
        "metrics": metrics,
        "videos": videos,
        "false_positive_clips": false_positive_clips,
        "warnings": warnings,
    }
    return report, warnings


def render_markdown(report: dict) -> str:
    lines = [
        "# Fire and Smoke Clip Evaluation", "",
        f"- Clips: {report['clip_count']}",
        f"- Model: `{report['model_path']}`",
        f"- Confidence threshold: {report['confidence_threshold']}",
        f"- Sampling: first frame, then every {report['sample_every_frames']} frames", "",
        "## Clip-level metrics", "",
        "| Class | TP | FP | TN | FN | Precision | Recall | F1 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, values in report["metrics"].items():
        fmt = lambda value: "undefined" if value is None else f"{value:.4f}"
        lines.append(f"| {name} | {values['tp']} | {values['fp']} | {values['tn']} | {values['fn']} | {fmt(values['precision'])} | {fmt(values['recall'])} | {fmt(values['f1'])} |")
    lines.extend(["", "## Per-video results", "", "| Video | Truth (fire, smoke) | Prediction (fire, smoke) | Frames sampled | Detections |", "|---|---|---|---:|---:|"])
    for video in report["videos"]:
        truth = video["ground_truth"]
        prediction = video["predictions"]
        lines.append(f"| `{video['video_path']}` | {truth['fire']}, {truth['smoke']} | {prediction['fire']}, {prediction['smoke']} | {video['sampled_frames']} / {video['decoded_frames']} | {len(video['detections'])} |")
    lines.extend(["", "Detection details (category, confidence, pixel bbox, one-based frame number) are in the JSON report.", ""])
    if report["false_positive_clips"]:
        lines.extend(["## False-positive clips", ""])
        lines.extend(f"- `{clip['video_path']}`: {', '.join(clip['classes'])}" for clip in report["false_positive_clips"])
        lines.append("")
    if report["warnings"]:
        lines.extend(["## Warnings", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])
        lines.append("")
    lines.append("This evaluation is exploratory and uses a small clip set; do not infer reliable detection performance from it.")
    return "\n".join(lines) + "\n"


def evaluate(manifest_path: Path, output_dir: Path, sample_every_frames: int = 30) -> tuple[Path, Path, dict]:
    if sample_every_frames < 1:
        raise ValueError("sample_every_frames must be at least 1")
    entries = read_manifest(manifest_path)
    model_path = Path(settings.fire_smoke_model_path)
    if not model_path.is_absolute():
        model_path = PROJECT_ROOT / model_path
    model_path = model_path.resolve()
    detector = FireSmokeDetector.load(
        model_path,
        input_size=settings.person_model_input_size,
        confidence_threshold=settings.fire_smoke_confidence_threshold,
    )
    results = [predict_video(detector, entry.video_path, sample_every_frames) for entry in entries]
    report, _warnings = build_report(
        entries, results, detector.confidence_threshold, sample_every_frames, model_path
    )
    output_dir = Path(output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "fire_smoke_evaluation.json"
    markdown_path = output_dir / "fire_smoke_evaluation.md"
    json_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, markdown_path, report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="CSV with video_path,fire_present,smoke_present")
    parser.add_argument("--output-dir", required=True, type=Path, help="Directory for JSON and Markdown reports")
    parser.add_argument("--sample-every-frames", type=int, default=30,
                        help="Sample frame 1 and then every N frames (default: 30)")
    args = parser.parse_args(argv)
    try:
        json_path, markdown_path, report = evaluate(args.manifest, args.output_dir, args.sample_every_frames)
    except Exception as exc:
        logger.error("Fire/smoke evaluation failed: %s", exc)
        print(f"Evaluation error: {exc}", file=sys.stderr)
        return 2
    for warning in report["warnings"]:
        print(f"WARNING: {warning}", file=sys.stderr)
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {markdown_path}")
    print(f"Evaluated {report['clip_count']} clips with threshold {report['confidence_threshold']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
