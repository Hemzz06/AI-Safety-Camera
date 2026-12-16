# AI Safety Camera backend

FastAPI service for video upload, OpenCV processing, YOLOv8 person and fire/smoke detection, session status, WebSocket events, model lifecycle management, annotated MP4 output, and SQLite incident records with repeated-evidence verification.

## Windows PowerShell

```powershell
cd "D:\AI Safety camera\backend"
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The API listens at `http://127.0.0.1:8001`; interactive documentation is at `/docs`.

## Pretrained detectors

The backend loads the supplied pretrained `models/yolov8n.pt` using Ultralytics and runs CPU inference on each decoded frame. The default relative weight path is resolved from the project root (`D:\AI Safety camera`), not the shell's current directory. `SAFETY_CAMERA_PERSON_MODEL_PATH` can override the path; relative override paths are also project-root relative. Optional inference settings are `SAFETY_CAMERA_PERSON_CONFIDENCE_THRESHOLD` (default `0.25`) and `SAFETY_CAMERA_PERSON_MODEL_INPUT_SIZE` (default `640`).

The detector returns only the model's COCO `person` class. Each stored session detection contains `category`, confidence, `[x1, y1, x2, y2]` pixel coordinates, and a one-based `frame_number`. Job/session status and per-frame detections are stored in SQLite and included in `processing_progress` event data. Verified repeated detections can create incidents under the conservative policy below. If the checkpoint is missing, corrupt, or incompatible, `GET /api/models` reports the detector as unavailable and readable video processing fails with that reason.

The person checkpoint was supplied at the project root. To obtain the official pretrained YOLOv8n weights again, use Ultralytics' documented workflow; see the [YOLOv8 guide](https://docs.ultralytics.com/models/yolov8).

### Fire and smoke detector

`models/fire_smoke.pt` is a YOLOv8n fine-tune from [rabahdev/fire-smoke-yolov8n](https://huggingface.co/rabahdev/fire-smoke-yolov8n), pinned to revision `13017fe8af477c25f5298d168e2dfede4b000753` (`best.pt`). SHA-256: `b91633799ceb052c814b4f8b77a37efc9a40f002d528df97d74463585fa4f28f`. The model card lists classes `0=smoke`, `1=fire`, fine-tuning on the D-Fire dataset, and test-split mAP50 of 0.754. At startup, the backend reads the loaded checkpoint's names and maps those labels dynamically; it refuses readiness unless both exact labels `fire` and `smoke` are present. The verified checkpoint reports `{0: smoke, 1: fire}`.

The model card declares AGPL-3.0, inherited from Ultralytics. D-Fire's [dataset repository](https://github.com/gaia-solutions-on-demand/DFireDataset) describes the collection and its CC0 release; it also notes some images came from third-party sources whose original terms may still apply. Review the [model card](https://huggingface.co/rabahdev/fire-smoke-yolov8n) and those terms before deployment, especially private or commercial use. The model card's metrics are author-reported, not independently reproduced here.

Readiness is visible at `GET /api/models`. `fire_smoke_detector` remains unavailable on missing/corrupt weights or absent labels, with its load error returned in the status payload. Retry loading with `POST /api/models/fire_smoke_detector/load`. Sessions fail clearly if either required detector is unavailable; detections from a frame are committed only after both detectors finish successfully for that frame.

Relative model paths resolve from the project root. Override with `SAFETY_CAMERA_FIRE_SMOKE_MODEL_PATH`; set `SAFETY_CAMERA_FIRE_SMOKE_CONFIDENCE_THRESHOLD` to tune the confidence threshold (default `0.25`). The detector runs on CPU and can be slow on long/high-resolution videos. It can produce false positives or miss hazards; in our real-video check it labeled a person's leg/ball as smoke at high confidence. Treat this only as an experimental visual detector, never as a certified life-safety alarm.

Run tests:

```powershell
cd "D:\AI Safety camera\backend"
\.venv\Scripts\Activate.ps1
python -m pytest -q
```

Configuration uses `SAFETY_CAMERA_` environment variables: `APP_NAME`, `DATABASE_PATH`, `VIDEO_DIRECTORY`, `PERSON_MODEL_PATH`, `FIRE_SMOKE_MODEL_PATH`, `PERSON_CONFIDENCE_THRESHOLD`, `FIRE_SMOKE_CONFIDENCE_THRESHOLD`, `PERSON_MODEL_INPUT_SIZE`, `INCIDENT_VERIFICATION_MIN_FRAMES`, `INCIDENT_VERIFICATION_WINDOW_FRAMES`, `MAX_UPLOAD_BYTES`, and `CORS_ORIGINS` (JSON array of explicit HTTP(S) origins; wildcard origins are rejected). Defaults allow `localhost` and `127.0.0.1` on development ports 3000 and 5173. If the frontend runs on another port, add that exact origin, for example `$env:SAFETY_CAMERA_CORS_ORIGINS='["http://localhost:5183","http://127.0.0.1:5183"]'`. Relative model paths resolve from the project root; database and video defaults are relative to the backend process directory.

## Frontend integration

Uploaded-video Demo Mode uses the `/api/videos` and `/api/sessions` routes. Browser Live Monitoring uses the separate `/api/live-camera/sessions` REST routes and `/api/ws/live-camera/{session_id}` socket documented in `docs/integration/LIVE_CAMERA_API.md`; the independent `/api/ws/events` socket carries incident notifications. CORS defaults explicitly allow both `localhost` and `127.0.0.1` on ports 3000 and 5173.

Use `POST /api/videos` with multipart field `file`, then `POST /api/sessions` with the returned `video_id`. Poll `GET /api/sessions/{session_id}` for accumulated `detections`, category counts, and `last_detections`; each detection has category, confidence, `[x1,y1,x2,y2]` pixel bbox, and one-based frame number. Or connect to `ws://127.0.0.1:8001/api/ws/events` for progress events containing person plus fire/smoke results. Stop with `POST /api/sessions/{session_id}/stop`. Verified incidents remain available through the existing list and review API and are announced through `incident_created` WebSocket events.

Session responses also include `source_filename`, `total_frames`, `created_at`, `updated_at`, `started_at`, and `completed_at`. Status and detection fields are read from SQLite, so completed, failed, and stopped sessions remain queryable after an app restart. At startup, sessions still marked `processing` are marked `failed` with `Processing interrupted by server restart`; completed, failed, and stopped sessions and their detections are left unchanged. Recovery is idempotent and does not retry inference. Uploaded source files must still be present on disk for annotated-video generation.

### Session persistence

Startup initializes the additive `video_sessions` and `frame_detections` tables in the configured SQLite database using `CREATE TABLE IF NOT EXISTS`. The session row stores its ID, safe source path/name, lifecycle timestamps/status, progress, frame and detection counts, error, and annotation path. Each genuine detector result is stored with its session ID, one-based frame number, category, confidence, and JSON XYXY bbox. Per-frame detections and counters are committed in one transaction, after both detectors return. Initialization does not drop, reset, or rewrite the existing `incidents` table or its rows; incidents continue to use the existing create/list/review API.

### Detection event verification

All genuine per-frame detections remain in `frame_detections`; verification only reads these rows. It groups detections by session and category in separate windows and creates a pending `simulation` incident only when the category has detections on at least the configured number of distinct frames within one frame window. Defaults are **8 supporting frames in a 30-frame window**. These are conservative starting values, not validated thresholds or a claim of accuracy; adjust with `SAFETY_CAMERA_INCIDENT_VERIFICATION_MIN_FRAMES` and `SAFETY_CAMERA_INCIDENT_VERIFICATION_WINDOW_FRAMES`. A 30-frame window corresponds to different elapsed time at different video frame rates.

Incident `category`, `session_id`, and an evidence reference carry the event summary. The additive nullable `incidents.verification_key` column and unique partial index make verified event creation idempotent. `incident_detection_links` stores the supporting raw `detection_id` values for each incident. Startup rechecks completed sessions, so a restart after processing but before incident creation can be reconciled without duplicating incidents. Existing manual incidents and their review status are preserved. Verification does not remove or rewrite detections, merge fire with smoke, or create incidents for categories without evidence.

### Annotated video

Request `GET /api/sessions/{session_id}/annotated-video` after the session status is `completed`. Swagger accepts `session_id` as a path parameter and returns a downloadable `video/mp4`; no query parameters are needed. It uses saved detections and does not rerun inference. Person boxes are green, fire red, and smoke orange, with category/confidence labels. Response headers give total and per-category counts. The server saves a separate file under `backend/data/videos/annotated/`; the original upload is never modified. A zero-detection session returns a playable unannotated copy. Missing sessions/source videos return 404 and incomplete sessions return 409. Uploaded videos, session metadata, detections, annotated copies, and incidents persist. OpenCV writes video frames only; audio is not copied.

### Video profile and presentation timestamps

Processing records actual decoded frame width/height, reported FPS and container frame count, decoded frame count, duration estimate, codec FOURCC, aspect ratio, orientation, rotation metadata when supplied by OpenCV, and timestamp monotonicity/dimension-change diagnostics. Every decoded frame's original one-based frame number and OpenCV presentation timestamp is persisted in SQLite with status, provenance, and a text representation preserving the full Python float precision available through `CAP_PROP_POS_MSEC`. OpenCV does not expose the container's original integer PTS/time-base directly. Missing timestamps are stored as null at the API boundary with `timestamp_status=missing`; no per-frame timestamp is synthesized from FPS. Duplicate and non-monotonic timestamps are explicitly identified. Short decode vs container frame count is reported as incomplete with a decode warning; OpenCV does not expose portable decoder error codes, so a short read is not automatically attributed to a specific corruption cause.

The session status response now includes the compact `video_profile`; each stored detection includes its frame timestamp. Retrieve paged frame timestamp records with:

```text
GET /api/sessions/{session_id}/profile?limit=1000&offset=0
```

The response includes the profile, `frame_timestamp_count`, and the requested `frame_timestamps` page. `limit` is 1–10,000 and `offset` is zero-based. Existing session and upload routes remain available.

Session creation keeps the existing request contract (`{"video_id":"..."}`) and frame-based defaults. Optional frame-stride sampling is available with `sampling_mode=frame_stride` and `frame_stride`; the API default is stride 1, preserving inference on every decoded frame. To opt in to elapsed-time sampling, pass `sampling_mode=elapsed_time` and a caller-selected positive `elapsed_interval_seconds`. Only frames with valid first/monotonic timestamps can be selected in elapsed mode; missing, duplicate, and non-monotonic timestamp records are retained but not sampled. Sampling decisions, skipped decoded-frame intervals, timestamp status counts, and gaps above the configured/derived sampling interval are included in `video_profile.sampling`. Detections and boxes remain in original decoded-frame pixel coordinates and retain their one-based decoded frame number.

The production frame verifier remains the default. Timestamp verification is opt-in and requires caller-supplied `timestamp_min_observations`, `timestamp_verification_duration_seconds`, and `timestamp_max_gap_seconds`. The optional `timestamp_consolidation_gap_seconds` defaults to that same caller-supplied maximum gap; no independent time threshold is selected. Missing, duplicate, non-monotonic, or over-maximum-gap observations split timestamp tracks. Qualifying consecutive windows may be consolidated; raw detection rows remain unchanged and all supporting detection IDs are linked to the incident. The processing configuration is persisted so completed sessions can be verified consistently after restart. No temporal threshold is assigned by the API or treated as a production default.

## Current scope

Uploaded-video processing runs person, fire, and smoke object detection only. Browser live-camera monitoring is implemented separately through `POST /api/live-camera/sessions`, `GET /api/live-camera/sessions/{session_id}`, and `/api/ws/live-camera/{session_id}`; it uses the same loaded model adapters but does not feed the uploaded-video `VideoService` pipeline or create incidents. Fighting and accident recognition, authentication, and automatic recovery/requeue remain future work. Interrupted jobs and live sessions are marked failed at startup; resuming inference after a process crash is not implemented.

## Real-model fire/smoke smoke test

To run the checkpoint against one frame of a real video in addition to mocked unit tests:

```powershell
cd "D:\AI Safety camera\backend"
$env:FIRE_SMOKE_SMOKE_TEST_VIDEO = "D:\path\to\real-fire-or-smoke-video.mp4"
python -m pytest -q tests/test_fire_smoke_detector.py -k actual_checkpoint
Remove-Item Env:\FIRE_SMOKE_SMOKE_TEST_VIDEO
```

The test skips if the checkpoint or video path is unavailable. It validates the real model output and does not require a positive detection in that frame.

## Fire/smoke clip evaluation

Run the opt-in evaluation CLI from the backend directory. It reads `video_path,fire_present,smoke_present` labels, validates every video path and boolean label, and loads the same fire/smoke checkpoint and confidence threshold configured for the backend. It does not load the person detector or change normal API startup. By default it samples frame 1 and every 30 frames after that; override the sampling stride with `--sample-every-frames` if needed. A clip is predicted positive for a class when at least one sampled frame returns a detection of that class. The report includes every sampled detection (category, confidence, pixel bbox, one-based frame number), per-video predictions, clip-level TP/FP/TN/FN/precision/recall/F1, false-positive clips, and warnings for classes without positive or negative examples. Undefined metric ratios are JSON `null` and shown as `undefined` in Markdown.

```powershell
cd "D:\AI Safety camera\backend"
python -m app.tools.evaluate_fire_smoke --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports"
```

Optional sampling stride:

```powershell
python -m app.tools.evaluate_fire_smoke --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports" --sample-every-frames 30
```

The output directory contains `fire_smoke_evaluation.json` and `fire_smoke_evaluation.md`. Treat metrics from a small set as exploratory; they do not establish reliable detection performance.

### Full detection and incident-verification evaluation

Run the offline full-pipeline evaluator against the original three-clip `manifest.csv`. That manifest is treated as the frozen baseline split; supplemental FIRESENSE clips in `expanded_manifest.csv` and clips held in `ambiguous_clips_for_review.md` are kept separate. The command loads the currently configured fire/smoke weights and confidence threshold, samples frame 1 then every five frames, persists real inference results in a temporary SQLite database, and applies the configured `EventVerifier` policy without starting FastAPI or using the configured database. It does not tune weights or thresholds.

The reports compare raw clip predictions (any class detection) with verified incident predictions. JSON includes sampled raw detections and verified incidents with supporting frame references; CSV summarizes each clip; Markdown contains separate fire/smoke metrics. Clips that cannot open, decode fully, or finish inference are listed with an explicit status/error and are excluded from aggregate confusion metrics rather than silently counted as negatives. `CAP_PROP_FRAME_COUNT` mismatches are reported as possible truncation/container count mismatches.

```powershell
cd "D:\AI Safety camera\backend"
python -m app.tools.evaluate_detection_verification --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\pipeline_verification" --sample-every-frames 5
```

Outputs are `detection_verification_evaluation.json`, `.csv`, and `.md`. The evaluator uses one temporary SQLite file which is deleted when the run ends. Reports include sampled frame counts, per-clip processing/inference times, total evaluation time, and whether the 8-frame verifier requirement can be reached in a 30-original-frame window at that sampling stride. Metrics are exploratory: clips are the independent units and sampled frames are not separate clips.

For a controlled stride comparison, run each interval with its own report directory. Every invocation creates a separate temporary SQLite database and leaves the original baseline report untouched:

```powershell
python -m app.tools.evaluate_detection_verification --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\sampling_experiment\stride_1" --sample-every-frames 1
python -m app.tools.evaluate_detection_verification --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\sampling_experiment\stride_2" --sample-every-frames 2
python -m app.tools.evaluate_detection_verification --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\sampling_experiment\stride_5" --sample-every-frames 5
```

### Resolution-aware full-frame versus tiled experiment

The evaluator supports `--inference-mode full-frame`, `tiled`, or `both`. Tiled mode uses the configured original checkpoint and confidence threshold, maps class names from checkpoint metadata, and samples the same frame 1 then every five frames unless overridden. The default tile is 640×640 with nominal 20% overlap; edge alignment distributes tiles evenly to cover the full frame, so actual overlap can be larger on dimensions that do not fit the nominal step. Actual tile coordinates are recorded per sampled frame. Class-aware NMS suppresses overlapping-tile duplicates at IoU 0.55. Tiling activates only when **both** source dimensions are greater than 640. Smaller frames use the full-frame detector unchanged; no source frame is upscaled by this feature.

Run both modes against the original frozen manifest. Each mode gets its own report directory and temporary SQLite database; no production incident rows or WebSocket events are created. JSON records per-frame original frame number, presentation timestamp/source, per-frame tile count, raw detections and bounding boxes. CSV and Markdown include profile, count, confidence, timing, and annotated example-frame paths. The example images are saved under each mode's `annotated_examples/` directory.

```powershell
cd "D:\AI Safety camera\backend"
python -m app.tools.evaluate_detection_verification --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\resolution_tiling" --sample-every-frames 5 --inference-mode both --tile-size 640 --tile-overlap 0.20 --duplicate-merge-iou 0.55
```

This writes separate reports under `resolution_tiling/full_frame/` and `resolution_tiling/tiled/`. Tile overlap and NMS IoU are experiment settings, not model confidence or event-verification thresholds. Results are exploratory and CPU runtime may be substantially longer for high-resolution clips because each sampled frame can require multiple model calls.

### Timestamp sampling and verification experiment

The opt-in temporal evaluator compares the existing frame-stride sampler plus frame verifier, elapsed-time sampler plus frame verifier, and both verification policies on each sampled set. It loads the configured checkpoint and confidence threshold, runs real inference twice per clip, and writes JSON, CSV, and Markdown reports. Each sampling run uses a temporary SQLite database; it does not access the configured database or publish WebSocket events.

For a comparable experiment based on the existing offline settings, the default frame stride is 5, the minimum observation count comes from the existing verifier (8), and the frame window is 30. With the approved per-clip derivation, the elapsed sampling interval is `5 × median positive adjacent PTS step`, the timestamp verification window is `30 × median positive adjacent PTS step`, and the maximum observation gap and event-consolidation gap both equal the derived sampling interval. The JSON records these exact per-clip values. This is an experiment mapping from existing settings, not a validated temporal policy. No interval is derived if a clip has no positive adjacent PTS steps; elapsed sampling then reports no temporal samples rather than fabricating timestamps.

```powershell
cd "D:\AI Safety camera\backend"
python -m app.tools.evaluate_temporal_pipeline --manifest "D:\AI Safety camera\backend\data\fire_smoke_eval\manifest.csv" --output-dir "D:\AI Safety camera\backend\data\fire_smoke_eval\reports\timestamp_experiment" --frame-stride 5
```

Output files are `timestamp_pipeline_comparison.json`, `.csv`, and `.md`. JSON preserves every decoded frame's timestamp value/status/provenance, sampled frame numbers, skipped intervals, large PTS gaps, raw detections and incident evidence. All metric comparisons are clip-level and exploratory; three frozen clips are not enough to establish accuracy.

