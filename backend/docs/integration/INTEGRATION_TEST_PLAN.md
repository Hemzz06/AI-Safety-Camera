# Backend Integration Test Plan

This is a readiness plan, not a claim that every scenario is already verified. Unit/API coverage exists for several cases; production-like tests still need a real service process, actual MP4 fixture, loaded checkpoints, and browser/client exercise. Use a disposable test environment and temporary SQLite database. Never point tests at the configured user database.

## Test layers

1. **Unit:** Pydantic validation, detector output parsing, profiler/sampler decisions, verifier grouping/deduplication, annotator geometry, repository migrations.
2. **API integration:** `TestClient` with temporary database/video directory and mocked detector adapters for deterministic contracts.
3. **Real-model opt-in:** actual configured weights and labeled/approved real clip; skip by default if unavailable. Report observations, not accuracy claims.
4. **End-to-end:** run Uvicorn, use HTTP upload/session/status/profile/incident routes, connect WebSocket client, download annotated output, and verify SQLite state/restart behavior.
5. **Frontend contract:** browser calls against `/docs`-generated OpenAPI behavior, CORS, JSON parsing, WebSocket reconnect and REST reconciliation.

## Cases and current evidence

| Area | Acceptance scenario | Existing coverage/status |
|---|---|---|
| Health/config | `GET /api/health` returns 200; CORS allows configured origins; missing model weights do not prevent app startup. | Health and unavailable readiness have API tests. Live browser/CORS deployment check remains needed. |
| Model integration | Load each configured adapter; verify true readiness only after checkpoint load; corrupt/missing files report unavailable; parse genuine model result classes/confidence/XYXY. | Person/fire-smoke detector unit and missing-weight API tests exist. Real-checkpoint test is opt-in. |
| Upload | Accept valid MP4 multipart, stable UUID response; reject wrong extension/MIME, empty, and over-limit body; ensure failed partial upload is removed. | Valid flow and invalid extension/oversize covered. Empty/body partial cleanup and actual decode quality can use more explicit tests. |
| Session lifecycle | Upload then start; assert 202/queued-to-processing-to-terminal, status polling, stop and persisted status after service recreation; invalid UUID and missing upload return errors. | Upload/session, failure, persistence, and recovery tests exist. Real server/polling concurrency remains end-to-end work. |
| Frame processing | Valid frames get monotonically numbered decoded-frame indices, original pixel coordinates, PTS provenance; every raw detector result persists; unreadable/truncated input is explicit. | Mocked processing, profile, persistence, and timestamp tests exist. Add real codecs/variable-rate media compatibility tests. |
| Verification | Isolated detections do not create incidents; repeated support creates one category-specific incident linked to raw detections; restart does not duplicate; review state survives. | Unit/repository/startup tests exist. Current frame defaults are experimental, not validated against sufficient reviewed data. |
| Annotated MP4 | Completed session downloads playable separate MP4 with boxes aligned to corresponding frame; source checksum unchanged; missing/incomplete cases error clearly. | Annotator and route tests exist. End-to-end playback validation in target browser remains needed. |
| WebSocket | Receive started/progress/completed/failed/readiness/incident messages; validate envelope/types; handle disconnect; reconnect then GET status/incidents for missed events. | Event emission covered in API processing tests; comprehensive websocket/reconnect or multi-worker tests are missing. |
| Incident REST | Create/list/update review; invalid status=422; missing incident=404; verified record links remain available. | API create/list/review and verifier link tests exist. Add filter/pagination contract tests if those interfaces are introduced. |
| Frontend/CORS | Browser from localhost:3000 or 5173 performs upload, session start/poll, incident list/review and annotated download; preflight succeeds. | CORS defaults configured; no frontend or browser E2E currently exists. |
| Restart/deployment | Stop/restart app during processing; stale processing marks failed, completed jobs verify idempotently, sessions/detections/incidents remain. | Temporary DB recovery and persistence tests exist. Multi-worker event and concurrent model load behavior need deployment tests. |

## End-to-end video upload through incident creation

Run from PowerShell in a disposable environment with configured required weights:

```powershell
cd "D:\AI Safety camera\backend"
python -m uvicorn app.main:app --host 127.0.0.1 --port 8001
```

1. `GET http://127.0.0.1:8001/api/health` and `GET /api/models`; verify required model readiness and capture versions/configuration.
2. `POST /api/videos` as multipart file `file`; store returned `video_id`.
3. `POST /api/sessions` JSON `{"video_id":"<id>"}`. For production behavior omit experimental sampling/verification fields.
4. Connect `ws://127.0.0.1:8001/api/ws/events`; correlate events by `session_id`. Poll `GET /api/sessions/{id}` as fallback until terminal.
5. Verify each stored detection uses actual decoded frame numbering and source pixel bbox; compare status counts to raw detections.
6. `GET /api/sessions/{id}/profile`; verify profile and timestamp count. If anomalies occur, check timestamps/statuses and decode warnings.
7. Verify an incident is created only when genuine persisted detections satisfy configured verifier requirements; inspect `/api/incidents` and supporting evidence IDs. A valid test clip may produce no incident if model has no repeated evidence; do not force/create a test incident as a substitute for inference.
8. `GET /api/sessions/{id}/annotated-video`; decode/play returned MP4 and verify it is separate from the source. Compare source hash before/after.
9. Restart against the same disposable DB; verify status/detections/review state persist and no duplicate verified event appears.
10. Test missing model, corrupt MP4, interrupted session, stop request, and disconnected WebSocket paths.

## Model integration matrix

- Weights missing → app serves health/models; model is `ready=false`; video processing fails clearly and creates no detection/incident rows.
- Weights corrupt or incompatible task/class names → load error retained; not ready; API retry returns 503.
- Successful load → expected class names verified from checkpoint metadata; no hardcoded class IDs without metadata validation.
- Real inference → validate output parsing against results objects and manually inspect representative detections. Mock results are limited to unit tests.
- Model exception mid-stream → session is failed, capture released, previous genuine raw rows remain; no fabricated detections.

## Frontend integration matrix

- CORS preflight from both configured dev ports; negative origin behavior documented.
- Multipart upload progress and server-side 413/415/empty responses.
- Session 202 handling, polling transitions, stop button behavior, and retry after network loss.
- Parse nullable timestamp and optional profile fields; tolerate unknown WebSocket event fields.
- WebSocket disconnect/reconnect then REST state reconciliation; no assumption of event replay.
- Incident review update reflects GET result; annotated MP4 downloads and plays in target browser.
- UI clearly presents simulation mode and source; do not display unreviewed detector outputs as confirmed incidents.

## Commands for current automated suite

```powershell
cd "D:\AI Safety camera\backend"
python -B -m pytest -q -p no:cacheprovider
```

Use `FIRE_SMOKE_SMOKE_TEST_VIDEO` only for the documented opt-in real-model smoke test. Current baseline at the last backend run: 75 passed, 1 skipped, and one Starlette/httpx TestClient deprecation warning; rerun after code changes and record the new result. The full suite uses temporary databases through fixtures.

## Readiness gaps to close

1. Add a true process-level Uvicorn/HTTP/WebSocket E2E test and browser contract check.
2. Add explicit typed WebSocket payload models, event IDs/replay semantics, auth/origin policy, and cross-worker broker before horizontal scaling.
3. Establish human-reviewed benchmark labels and validate model/verifier behavior; current clips and thresholds do not support accuracy claims.
4. Add source abstraction for live cameras only after lifecycle and timestamp contracts are agreed.
