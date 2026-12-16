# Live Camera Implementation

## Summary

Added browser webcam streaming as a separate live-camera feature. At implementation time, the UI was a standalone development page served at `GET /api/live-camera` (`http://127.0.0.1:8001/api/live-camera`). The React frontend now provides the primary Live Monitoring UI; the standalone page remains available for backend protocol checks. Both request video without audio, offer camera selection and preview, and render boxes only from backend responses.

The existing `/api/ws/events` incident notification socket is unchanged. Camera frames go to the dedicated `/api/ws/live-camera/{session_id}` socket. Live sessions/detections use new additive SQLite tables, separate from uploaded video sessions. Live frames are processed by the existing `ModelManager` detector adapters. The live path does not persist JPEG/video frames or create incidents; the UI separately listens to existing incident notifications.

## Models

The configured files were present and loaded successfully during implementation:

- Fire/smoke checkpoint: `D:\AI Safety camera\models\fire_smoke.pt`; names loaded from checkpoint metadata are `smoke=0`, `fire=1`.
- Person checkpoint: `D:\AI Safety camera\models\yolov8n.pt`; the detector validated its `person` class from model names (class ID 0 in the loaded COCO checkpoint).

No weights were changed or downloaded. Confidence settings continue to come from existing `SAFETY_CAMERA_FIRE_SMOKE_CONFIDENCE_THRESHOLD` and `SAFETY_CAMERA_PERSON_CONFIDENCE_THRESHOLD` configuration (both default to 0.25). If a model fails to load, live-session creation returns 503 with an unavailable reason; no readiness is fabricated.

## Processing limits

Browser page defaults: 2 FPS maximum, JPEG quality 0.75, max image dimension 1280 px. The page captures only when its previous frame response has arrived; it has no frame queue. Server defaults are configurable using `SAFETY_CAMERA_LIVE_CAMERA_MAX_FPS`, `SAFETY_CAMERA_LIVE_CAMERA_JPEG_QUALITY`, `SAFETY_CAMERA_LIVE_CAMERA_MAX_DIMENSION`, `SAFETY_CAMERA_LIVE_CAMERA_MAX_FRAME_BYTES`, `SAFETY_CAMERA_LIVE_CAMERA_MAX_CONNECTIONS`, and `SAFETY_CAMERA_LIVE_CAMERA_MAX_SESSIONS`. Browser quality is configured in the page; the server validates JPEG type/size/dimensions but cannot infer the encoder quality factor from the encoded JPEG.

The image is downscaled proportionally to the configured maximum dimension; aspect ratio is preserved. Detector boxes use the decoded browser-frame coordinate system. Browser preview uses the same capture dimensions for the overlay canvas.

## Persistence and cleanup

`live_camera_sessions` records `source_type=live_camera`, lifecycle status, timestamps, and last accepted sequence. `live_camera_detections` records sequence, ISO capture timestamp, original dimensions, category, confidence, bbox, and processing duration. Both tables use `CREATE TABLE IF NOT EXISTS`; existing incident/video tables are left alone.

At startup, any live session left `active` by a prior process is marked `failed` with a restart-interruption error. This is additive and does not affect uploaded-video sessions, incidents, or prior terminal live sessions. Session detections are retrievable from `GET /api/live-camera/sessions/{session_id}/detections`.

Stop button stops all local MediaStream tracks, closes both sockets, and calls the live stop endpoint. Page hide also stops local camera tracks and closes sockets. A normal WebSocket disconnect marks its active session stopped; an inference/protocol failure marks it failed. There is no production incident creation in this live path.

## Remaining limitations

- Browser camera access requires a secure context (HTTPS or localhost) and user permission.
- Automated tests use mocked model adapters and generated in-memory JPEG frames. They verify the protocol and persistence, not detector quality or physical camera hardware.
- The standalone page is for local development; it is not a production frontend, user-authenticated, or served with a bundled asset pipeline.
- Server inference is synchronous per connection and CPU-based through existing detector adapters. Maximum frame rate/connections bound work, but high load can still increase latency.
- EventHub is process-local; multi-worker deployments do not share WebSocket notifications.
- Live event verification and automatic incident creation are intentionally not enabled. The UI can show incidents created through existing incident flows, but this feature itself persists detections only.
- Browser-provided capture timestamp is client wall-clock time; it is not a synchronized camera hardware PTS.
