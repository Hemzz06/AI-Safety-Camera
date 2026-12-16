# Live Camera Test Report

## Automated results

Executed from `D:\AI Safety camera\backend` using the project interpreter, Python 3.14.4.

Focused live-camera tests:

```powershell
python -B -m pytest -q -p no:cacheprovider tests/test_live_camera.py
```

Result: **6 passed**, 1 Starlette/httpx deprecation warning, 0.56 seconds.

Full backend suite:

```powershell
python -B -m pytest -q -p no:cacheprovider
```

Result: **81 passed, 1 skipped**, 1 Starlette/httpx deprecation warning, 4.68 seconds.

The skipped test is the repository's existing opt-in test. Tests use temporary SQLite databases and mocked detectors for the live-frame protocol. Coverage includes fire/smoke/person result integration, bbox coordinate bounds, sequence and MIME/dimension validation, invalid JPEG failure, persistence after repository recreation, startup recovery, stop behavior, unavailable-model response, uploaded-video API compatibility, and the existing incident WebSocket.

The inline browser JavaScript was extracted with configured values and passed `node --check` (Node v24.15.0).

## Manual camera check

No physical webcam/browser permission session was exercised by the automated suite. Verify on a laptop:

1. From `D:\AI Safety camera\backend`, run `python -m uvicorn app.main:app --reload --port 8001`.
2. Open `http://127.0.0.1:8001/api/live-camera` in a browser.
3. Select a camera if several are listed, click **Start Camera**, and grant camera permission. No microphone permission should be requested.
4. Confirm the preview preserves its aspect ratio and the status changes to live frames with latency and detections. Detections depend on scene content and the actual loaded model outputs.
5. Click **Stop Camera**. Confirm the preview stops and the camera indicator turns off.
6. Use the session ID displayed in the page to inspect `GET /api/live-camera/sessions/{session_id}` and `GET /api/live-camera/sessions/{session_id}/detections`.
7. Confirm the existing uploaded-video routes and `/api/ws/events` remain available.

## Limits of this verification

These tests validate API protocol, persistence, and resource lifecycle logic with mocked frame detections. They do not measure fire/smoke/person accuracy, real-time throughput on every machine, camera-driver compatibility, or browser UI rendering. The existing configured weights were separately confirmed present and loadable: `models/fire_smoke.pt` (metadata names `smoke=0`, `fire=1`) and `models/yolov8n.pt` (person class found by model-name lookup). No weights or thresholds were changed. Live processing does not create incidents; the page can display notifications emitted by the existing incident flow.
