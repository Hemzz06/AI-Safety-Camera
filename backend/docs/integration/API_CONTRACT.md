# AI Safety Camera REST API Contract

Base URL: `http://127.0.0.1:8001`; all routes below are mounted under `/api`. Interactive OpenAPI documentation is at `/docs` when the service is running.

## Endpoints

| Method | Route | Purpose |
|---|---|---|
| GET | `/health` | Process health only (`{"status":"ok","service":"ai-safety-camera"}`). Does not assert model readiness. |
| GET | `/models` | Readiness list: `{"models":[{"name":"person_detector","ready":false,"error":"..."}, ...]}`. |
| POST | `/models/{name}/load` | Retry registered model load. Returns `{"name":"...","ready":true}` on success. |
| POST | `/videos` | Multipart upload, field `file`; returns upload ID and stored path. |
| POST | `/sessions` | Create and start background video processing. |
| GET | `/sessions/{session_id}` | Read SQLite-backed session/status, counts, detections and profile. |
| GET | `/sessions/{session_id}/profile?limit=1000&offset=0` | Profile plus paged decoded-frame timestamps. `limit` 1–10,000; `offset` ≥0. |
| POST | `/sessions/{session_id}/stop` | Request processing stop; returns updated session. |
| GET | `/sessions/{session_id}/annotated-video` | Generate/retrieve a separate MP4 annotated from stored detections. |
| POST | `/incidents` | Create a manual incident. |
| GET | `/incidents?limit=100&offset=0` | List incidents, newest timestamp first; limit 1–500. |
| PATCH | `/incidents/{incident_id}/review` | Set review status. |
| WS | `/ws/events` | WebSocket stream of application events (see `WEBSOCKET_CONTRACT.md`). |

## Request and response details

### Upload

`POST /api/videos` uses `multipart/form-data`, file field `file`. The filename extension must be `.mp4`; MIME must be `video/mp4` or `application/octet-stream`. Maximum size defaults to 500 MiB (`SAFETY_CAMERA_MAX_UPLOAD_BYTES`). Empty files are rejected.

Success `201`:

```json
{"video_id":"<uuid>","filename":"camera.mp4","size_bytes":123456,"path":"<server stored path>"}
```

The server-generated `video_id` is the basename of the stored MP4. The path is server-local and should not be used by a browser as a URL.

### Start processing

`POST /api/sessions` returns `202` and a `SessionStatus` object. Required field is `video_id` from upload. Optional processing fields:

```json
{
  "video_id":"<uuid>",
  "sampling_mode":"frame_stride",
  "frame_stride":1,
  "verification_mode":"frame"
}
```

`sampling_mode` is `frame_stride` (default) or `elapsed_time`; elapsed mode requires positive `elapsed_interval_seconds`. `verification_mode` is `frame` (production default) or `timestamp`; timestamp mode requires `timestamp_min_observations`, `timestamp_verification_duration_seconds`, and `timestamp_max_gap_seconds`. `timestamp_consolidation_gap_seconds` is optional. These experimental temporal settings are caller supplied; they are not validated safety thresholds.

### Session status and detections

Session statuses: `queued`, `processing`, `completed`, `failed`, `stopped`. Core response fields:

```json
{
  "session_id":"...","source_filename":"...","video_path":"<server path>",
  "status":"completed","progress":1.0,"total_frames":100,"frames_processed":100,
  "person_detection_count":0,"fire_detection_count":0,"smoke_detection_count":0,
  "detections":[{
    "category":"smoke","confidence":0.82,"bbox":[10,20,80,90],
    "frame_number":5,"timestamp_seconds":0.16,
    "timestamp_source":"opencv_pos_msec","timestamp_status":"monotonic",
    "timestamp_value_text":"0.16","coordinate_space":"original_decoded_frame_pixels"
  }],
  "last_detections":[],"error":null,"video_profile":{}
}
```

Categories are `person`, `fire`, `smoke`; confidence is 0–1; bbox is pixel XYXY; `frame_number` is one-based decoded-frame order. Timestamp may be null for missing PTS; source/status/precision provenance are provided. No missing frame is synthesized. Full session responses may be large because all raw detections are returned.

The profile endpoint returns `session_id`, `video_profile`, `frame_timestamp_count`, and `frame_timestamps` entries with frame number, timestamp seconds, source, status, and precision text. Missing timestamp seconds are null.

### Incidents

`POST /api/incidents` accepts:

```json
{"category":"smoke","confidence":0.82,"timestamp":"2026-11-25T12:00:00Z","session_id":"...","evidence_reference":"...","review_status":"pending","mode":"simulation"}
```

`category` is currently an unconstrained non-empty string (maximum 100); confidence and timestamp may be null only for confidence. `review_status`: `pending`, `reviewed`, `dismissed`. `mode`: `simulation` (default) or `live`. Response adds integer `incident_id`.

`PATCH /api/incidents/{incident_id}/review` body: `{"review_status":"reviewed"}`. Response is the updated incident.

### Annotated video

`GET /api/sessions/{session_id}/annotated-video` returns `video/mp4` download. It requires a completed session, reads saved detections, and writes a separate output. Headers include `X-Detection-Count`, per-category count headers, and `X-Annotation-Note`.

## Error responses

JSON API errors generally use FastAPI shape `{"detail": ...}`. Validation errors are `422` with Pydantic error arrays. Observed route-level responses:

| Status | Cases |
|---|---|
| 400 | Invalid upload UUID in session creation; empty upload. |
| 404 | Unregistered model; uploaded video/session/incident/source video not found. |
| 409 | Annotated video requested before session completion. |
| 413 | Upload exceeds configured byte limit. |
| 415 | Non-MP4 suffix or unsupported MIME. |
| 422 | Invalid review value, query constraints, request validation, or video annotation failure. |
| 503 | Registered model load failed; response detail includes model error. |
| 500 | Unhandled API exception returns generic detail; exception is logged server-side. |

Video processing errors are normally represented in a session (`status=failed`, `error`) and `processing_failed` WebSocket event, not returned from the already accepted background request. The upload endpoint validates extension/MIME/size, not that the bytes are a decodable MP4; decoding failure occurs during processing.

## Integration notes / gaps

- No authentication/authorization, API version negotiation, pagination envelope, incident filtering, public file-serving URL, or OpenAPI-specific frontend SDK contract exists.
- Health is process-only; query `/models` separately for readiness.
- Upload response exposes a local filesystem path. Frontends should retain `video_id`, not depend on that path.
- `category` on manually created incidents is broader than detection category; distinguish manual and verified records by `evidence_reference`/links where available.
- Browser live-camera ingestion is implemented as a separate session REST API and `/ws/live-camera/{session_id}` endpoint; it does not use the uploaded-video `/sessions` processing route. See [`LIVE_CAMERA_API.md`](LIVE_CAMERA_API.md) for that contract. The `mode=live` incident field is independent of live-camera session creation.
