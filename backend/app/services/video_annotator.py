"""Render stored person detections onto a separate copy of a completed video."""

import math
import os
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any

import cv2


class VideoAnnotationError(RuntimeError):
    pass


class VideoSourceNotFound(FileNotFoundError):
    pass


class VideoAnnotator:
    COLORS = {"person": (0, 255, 0), "fire": (0, 0, 255), "smoke": (0, 165, 255),
              "machete": (0, 0, 180), "knife": (0, 0, 180), "baseball bat": (0, 0, 180),
              "rifle": (0, 0, 180), "gun": (0, 0, 180)}
    COLORS["fall"] = (255, 0, 180)

    def create(self, source_path: Path, output_path: Path,
               detections: list[dict[str, Any]]) -> Path:
        source_path = Path(source_path)
        output_path = Path(output_path)
        if not source_path.is_file():
            raise VideoSourceNotFound(f"Source video is missing: {source_path}")
        if source_path.resolve() == output_path.resolve():
            raise VideoAnnotationError("Annotated output must be a separate file from the source video")

        detections_by_frame: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for detection in detections:
            category = detection.get("category")
            if category not in self.COLORS:
                continue
            try:
                frame_number = int(detection["frame_number"])
                confidence = float(detection["confidence"])
                bbox = [float(value) for value in detection["bbox"]]
            except (KeyError, TypeError, ValueError) as exc:
                raise VideoAnnotationError(f"Invalid stored person detection: {detection}") from exc
            if frame_number < 1 or len(bbox) != 4 or not all(math.isfinite(v) for v in [confidence, *bbox]):
                raise VideoAnnotationError(f"Invalid stored person detection: {detection}")
            if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                raise VideoAnnotationError(f"Invalid XYXY bounding box in stored detection: {bbox}")
            detections_by_frame[frame_number].append(
                {"category": category, "confidence": confidence, "bbox": bbox}
            )

        output_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = output_path.with_name(f"{output_path.stem}.{uuid.uuid4().hex}.tmp.mp4")
        capture = cv2.VideoCapture(str(source_path))
        if not capture.isOpened():
            capture.release()
            raise VideoAnnotationError(f"OpenCV could not read source video: {source_path}")

        writer = None
        frame_number = 0
        output_size: tuple[int, int] | None = None
        try:
            try:
                fps = float(capture.get(cv2.CAP_PROP_FPS))
                if not math.isfinite(fps) or fps <= 0:
                    fps = 30.0
                while True:
                    ok, frame = capture.read()
                    if not ok:
                        break
                    frame_number += 1
                    frame_height, frame_width = frame.shape[:2]
                    if output_size is None:
                        output_size = (frame_width, frame_height)
                        writer = cv2.VideoWriter(
                            str(temporary_path), cv2.VideoWriter_fourcc(*"mp4v"), fps, output_size
                        )
                        if not writer.isOpened():
                            raise VideoAnnotationError("OpenCV could not create the annotated MP4 file")

                    output_width, output_height = output_size
                    scale_x = output_width / frame_width
                    scale_y = output_height / frame_height
                    if (frame_width, frame_height) != output_size:
                        frame = cv2.resize(frame, output_size, interpolation=cv2.INTER_LINEAR)

                    for detection in detections_by_frame.get(frame_number, []):
                        x1, y1, x2, y2 = detection["bbox"]
                        x1 = max(0, min(output_width - 1, int(round(x1 * scale_x))))
                        y1 = max(0, min(output_height - 1, int(round(y1 * scale_y))))
                        x2 = max(0, min(output_width - 1, int(round(x2 * scale_x))))
                        y2 = max(0, min(output_height - 1, int(round(y2 * scale_y))))
                        if x2 <= x1 or y2 <= y1:
                            continue
                        color = self.COLORS[detection["category"]]
                        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
                        label = f"{detection['category']} {detection['confidence']:.2f}"
                        text_y = y1 - 8 if y1 >= 20 else min(output_height - 2, y1 + 18)
                        cv2.putText(frame, label, (x1, text_y), cv2.FONT_HERSHEY_SIMPLEX,
                                    0.5, color, 2, cv2.LINE_AA)
                    writer.write(frame)

                if frame_number == 0 or writer is None:
                    raise VideoAnnotationError("Source video contains no readable frames")
                invalid_frames = [number for number in detections_by_frame if number > frame_number]
                if invalid_frames:
                    raise VideoAnnotationError(
                        f"Stored detections refer to frame {max(invalid_frames)}, "
                        f"but source video has only {frame_number} frames"
                    )
            finally:
                capture.release()
                if writer is not None:
                    writer.release()
        except Exception:
            temporary_path.unlink(missing_ok=True)
            raise

        if not temporary_path.is_file() or temporary_path.stat().st_size == 0:
            temporary_path.unlink(missing_ok=True)
            raise VideoAnnotationError("OpenCV did not produce a playable annotated video")
        try:
            os.replace(temporary_path, output_path)
        except OSError as exc:
            temporary_path.unlink(missing_ok=True)
            raise VideoAnnotationError(f"Could not save annotated video: {exc}") from exc
        return output_path
