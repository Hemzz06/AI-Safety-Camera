# Backend Module Integration Guide

This guide describes the current module seams in `backend/app`. The FastAPI lifespan in `app/main.py` composes configuration, SQLite repositories, `ModelManager`, `EventHub`, `EventVerifier`, and `VideoService`. Production modules should be injected at those seams; offline tools should use temporary SQLite and must not publish to the production event hub.

## Data flow

```text
Frontend -> POST /videos -> stored MP4 + video_id
Frontend -> POST /sessions -> SQLite session + background VideoService.process
VideoService -> VideoProfiler -> timestamp rows/profile
VideoService -> ModelManager -> person + fire/smoke detector adapters
VideoService -> raw frame_detections in SQLite -> EventVerifier -> linked incidents
VideoService -> WebSocket progress/events; GET APIs read SQLite state
```

## Module contracts

### Detector/model contributor

Register a lazy loader with `ModelManager.register(name, loader)` and expose readiness only after the loader returns a usable adapter. Loader failures become `ready=false` plus the captured error. Current names are `person_detector` and `fire_smoke_detector`; `VideoService.process` expects both adapters.

Adapter input: decoded OpenCV BGR `numpy.ndarray`, and keyword `frame_number` (one-based decoded order). Adapter output: a list of dictionaries matching the detection shape:

```python
{"category": "smoke", "confidence": 0.82, "bbox": [x1, y1, x2, y2], "frame_number": 5}
```

Boxes are pixel XYXY coordinates in the original decoded frame coordinate space. `VideoService` adds timestamp provenance before persistence. Categories accepted by the session API are person/fire/smoke. Do not fabricate detections or emit incidents from the adapter. Keep confidence threshold and class-name mapping explicit and sourced from the loaded checkpoint. Model output must be parsed from real inference results.

### Video source / decoder contributor

The uploaded-video source contract is a saved MP4 path under configured `video_directory`; session creation resolves an upload UUID to `<uuid>.mp4`. Processing opens it with `cv2.VideoCapture`, decodes sequentially, assigns one-based decoded frame numbers, releases capture in `finally`, and records profiler timestamps. Browser webcam ingestion is implemented separately by `LiveCameraService` through live-camera session REST routes and `/ws/live-camera/{session_id}`. It processes client-supplied JPEG frames and does not act as a source adapter for uploaded-video `VideoService` sessions.

### Sampler and temporal verification contributor

`TimestampAwareSampler` takes a one-based frame number plus a timestamp record (`timestamp_seconds`, `timestamp_source`, `timestamp_status`, `timestamp_value_text`) and returns whether inference should run. Default API mode is frame stride 1. Elapsed sampling requires an explicit positive interval. Missing/duplicate/non-monotonic timestamps are retained, marked, and excluded from elapsed selection.

Production default `EventVerifier` groups by session/category and frame window; configured defaults are 8 distinct frames in a 30-frame window. The experimental `TimestampEventVerifier` requires explicit minimum observations, duration, max gap, and optional consolidation gap. It consumes stored detection rows and creates incidents only for supporting categories. Raw detection rows remain authoritative evidence and are not rewritten. Incident rows link supporting detection IDs and are idempotently keyed.

Do not treat current temporal values as validated. Changes to event policy need isolated unit tests, temporary DB tests, backward-compatible mode selection, explicit provenance, and evaluation on human-reviewed clip labels.

### Persistence contributor

Use `VideoSessionRepository` and `IncidentRepository`; do not connect directly from feature code unless adding a repository method. The DB currently stores video sessions, raw frame detections, per-frame timestamps, incidents, verification keys, and incident-detection links. Schema initialization is additive. Tests use `tests/conftest.py` temporary DB fixture. Never use configured production DB for offline experiments.

Session statuses: queued → processing → completed/failed/stopped. Startup fails stale processing sessions with an interruption error and retries idempotent verification for completed sessions. Existing incident review values must be preserved.

### API/frontend contributor

Routes are in `app/api/routes.py`, mounted under `/api`. Pydantic request/response models are in `app/schemas`. Reuse `SessionStatus`, `FrameDetection`, `Incident`, and `EventMessage` instead of inventing a second shape. Read status from REST/SQLite after reconnect; WebSocket is transient and has no replay or durable cursor.

Browser origin defaults are `http://localhost:3000`, `http://127.0.0.1:3000`, `http://localhost:5173`, and `http://127.0.0.1:5173`. Configure `SAFETY_CAMERA_CORS_ORIGINS` as a JSON string array of explicit HTTP(S) origins; wildcard origins are rejected. CORS does not provide authentication.

## Adding an integration module

1. Define a typed input/output contract and error behavior before route wiring.
2. Add the service under `app/services` and register/compose it in `create_app` lifespan.
3. Keep route handlers thin; use Pydantic schemas and existing exception conventions.
4. Persist durable state via repository methods; preserve existing rows and add only additive migrations.
5. Publish typed `EventMessage` only for appropriate transitions. Do not use events as the sole source of truth.
6. Add temporary-database unit/integration tests; mock model output only in unit tests. Real-model tests remain opt-in.
7. Update API/WebSocket docs and README for any contract change.
8. Run focused tests followed by `python -B -m pytest -q -p no:cacheprovider` from `backend`.

## Existing interfaces vs missing seams

**Present:** video upload/session lifecycle; model registry/readiness; person and fire/smoke adapters; frame-level raw detections; PTS provenance; SQLite persistence; frame and experimental timestamp verifiers; annotated MP4 download; REST incident review; transient progress WebSocket.

**Missing or incomplete:** a live source adapter that feeds webcam frames through the uploaded-video `VideoService` pipeline and a camera device registry; authentication/authorization; role-based incident review; event replay/acknowledgment; incident query filters and session pagination; explicit typed error response models; upload content sniffing/decodability validation before acceptance; operational metrics/health dependency checks; shared frontend SDK/contract tests; cross-process WebSocket fanout; model version/provenance attached to each stored detection; verified fire/smoke annotation labels sufficient to validate thresholds.

## Local run

```powershell
cd "D:\AI Safety camera\backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

Use `/docs` to inspect the deployed OpenAPI schema. Detailed payloads are in `API_CONTRACT.md`; WebSocket messages are in `WEBSOCKET_CONTRACT.md`.
