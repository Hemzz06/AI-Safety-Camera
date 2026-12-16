# Live Camera API

Base URL defaults to `http://127.0.0.1:8001`; REST routes use `/api`. Browser camera access requires localhost or HTTPS. This protocol is independent from existing uploaded video routes and `/api/ws/events`.

## 1. Check readiness

`GET /api/models` lists `person_detector` and `fire_smoke_detector`. Both must be ready. If either is unavailable, `POST /api/live-camera/sessions` returns `503` with `{"detail":"<model> unavailable: <reason>"}`.

## 2. Create live session

`POST /api/live-camera/sessions` with no body. Success `201`:

```json
{"session_id":"<uuid>","source_type":"live_camera","status":"active","created_at":"...","updated_at":"...","stopped_at":null,"last_sequence":0,"error":null,"detection_count":0}
```

Errors: `429` at configured maximum active session count.

## 3. Connect to dedicated ingest socket

Connect to `ws://127.0.0.1:8001/api/ws/live-camera/{session_id}` or `wss://...`. One active connection per session; configured global connection/session limits apply. An unknown/inactive session closes with code 4404; duplicate connection uses 4409; connection limit uses 4429.

For every frame send two WebSocket messages in order:

1. Text JSON metadata:

```json
{"sequence":1,"capture_timestamp":"2026-11-25T12:00:00.000Z","width":640,"height":480,"mime_type":"image/jpeg"}
```

2. Binary payload containing the corresponding JPEG bytes.

Sequence numbers must be strictly increasing positive integers. Timestamp must be ISO-8601. JPEG width/height must exactly match metadata. Only `image/jpeg` is accepted. The encoded byte limit and maximum frame dimension are server configured. If incoming frames exceed configured server FPS, response is `{"type":"frame_skipped","session_id":"...","sequence":N,"reason":"maximum_fps"}`; client should skip while busy and not enqueue frames.

Successful response:

```json
{
  "type":"frame_result","session_id":"<uuid>","sequence":1,
  "capture_timestamp":"2026-11-25T12:00:00.000Z","width":640,"height":480,
  "processing_ms":84.3,
  "detections":[
    {"category":"person","confidence":0.91,"bbox":[10,20,70,120],
     "frame_sequence":1,"frame_timestamp":"2026-11-25T12:00:00.000Z","processing_ms":84.3}
  ]
}
```

Categories are `person`, `fire`, `smoke`; boxes are pixel XYXY coordinates in the JPEG decoded dimensions. Inference uses existing configured model confidence values. Invalid framing, image, dimensions, sequence, or detector failure returns `{"type":"error","message":"...","sequence":N}` then closes the socket; failed sessions retain the error. Persisted results contain only actual model output.

## 4. Status and stop

- `GET /api/live-camera/sessions/{session_id}` — current lifecycle, sequence and detection count.
- `GET /api/live-camera/sessions/{session_id}/detections` — persisted genuine detections, including sequence, timestamp, source dimensions, category, confidence, bbox and processing duration.
- `POST /api/live-camera/sessions/{session_id}/stop` — mark stopped; returns session record; missing session is `404`.
- Normal client disconnect also stops the active session.

The status and detection routes return `404` for an unknown session. If the server restarts while a live session is active, startup marks it `failed` with `Live camera connection interrupted by server restart`; existing terminal sessions are not changed. A stop request prevents subsequent frames from being processed.

The incident broadcast socket remains `ws://127.0.0.1:8001/api/ws/events` and is not used for binary frame upload. Live-camera processing currently does not create incidents; it may observe `incident_created` notifications from existing incident workflows.

## Browser reference

The local test page at `GET /api/live-camera` implements this protocol, camera selection, preview, overlays, no-microphone capture, and local track release. Manual use requires serving the backend on localhost and opening that URL.

The page is rendered using `SAFETY_CAMERA_LIVE_CAMERA_MAX_FPS` (default `2`), `SAFETY_CAMERA_LIVE_CAMERA_JPEG_QUALITY` (default `75` percent) and `SAFETY_CAMERA_LIVE_CAMERA_MAX_DIMENSION` (default `1280`) settings. It allows a user to lower FPS/quality. The server independently enforces maximum FPS, dimension, bytes, connection count and active session count.
