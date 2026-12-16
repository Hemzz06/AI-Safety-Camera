# WebSocket Event Contract

Endpoint: `ws://127.0.0.1:8001/api/ws/events` (use `wss://` behind a TLS-terminating deployment). No query parameters, authentication, subscription message, replay cursor, heartbeat contract, or acknowledgment protocol is currently defined. On connection the server accepts and broadcasts all events to all connected clients; there is no per-session filtering.

## Envelope

Every event uses `EventMessage` and is serialized as JSON:

```json
{"type":"processing_progress","timestamp":"2026-11-25T12:00:00Z","session_id":"<uuid>","data":{}}
```

`timestamp` is UTC ISO-8601. `session_id` is nullable; `data` is an object. Consumers should tolerate unknown fields/types, handle disconnects, reconnect, then reconcile through REST (`GET /api/sessions/{id}`, `/api/incidents`). Events are transient and may be lost while disconnected.

## Event types

### `processing_started`

Published after a session enters processing. Data: `{}`.

### `processing_progress`

Published on the first frame, every 30 frames, or whenever detections are nonempty. Data:

```json
{
  "frames_processed": 30,
  "progress": 0.3,
  "detections": [],
  "person_detections": [],
  "fire_smoke_detections": [],
  "detection_counts":{"person":0,"fire":0,"smoke":0},
  "sampled":true,
  "timestamp":{
    "frame_number":30,"timestamp_seconds":1.16,
    "timestamp_source":"opencv_pos_msec","timestamp_status":"monotonic",
    "timestamp_value_text":"1.16","coordinate_space":"original_decoded_frame_pixels"
  }
}
```

Detection objects use `category`, `confidence`, `bbox` pixel XYXY, one-based `frame_number`, timestamp fields, and `coordinate_space=original_decoded_frame_pixels`. When frame is not sampled, detection arrays may be empty while the timestamp still refers to the decoded frame.

### `processing_completed`

Published at terminal normal stop/completion. Data:

```json
{"status":"completed","frames_processed":100,"detection_counts":{"person":0,"fire":0,"smoke":0}}
```

The `status` can be `completed` or `stopped`.

### `processing_failed`

Published on processing exception. Data: `{"error":"..."}`. Session status also stores the error. A corrupt/unreadable input or unavailable required model fails processing.

### `model_readiness`

Published on explicit `POST /api/models/{name}/load` attempt. Data: `{"name":"fire_smoke_detector","ready":true,"error":null}`. Startup model load status can be queried with `GET /api/models`; startup does not promise a readiness event was observed by clients.

### `incident_created`

Published for manually created incidents and newly created verified incidents. `session_id` may be null for a manual incident. Data is the incident record; verified incident data additionally includes `supporting_detection_ids` when emitted from `VideoService`.

```json
{
  "incident_id":12,"category":"smoke","confidence":0.81,
  "timestamp":"2026-11-25T12:00:00Z","session_id":"<uuid>",
  "evidence_reference":"session:<uuid>:frames:1-12",
  "review_status":"pending","mode":"simulation",
  "supporting_detection_ids":[4,8,12]
}
```

Verified events are sent only on new incident creation, not on idempotent retry. Raw detections remain available through session status/storage.

## Connection example

```javascript
const ws = new WebSocket("ws://127.0.0.1:8001/api/ws/events");
ws.onmessage = ({ data }) => {
  const event = JSON.parse(data);
  if (event.type === "processing_progress") updateSession(event.session_id, event.data);
  if (event.type === "incident_created") refreshIncidents();
};
ws.onclose = () => scheduleReconnectAndFetchCurrentState();
```

Browser page origins should match configured CORS origins for REST calls. WebSocket origin/authentication policy is not separately configured in the current application. `EventHub` is in-process and has no cross-worker broker; multi-worker deployment will not broadcast across workers.

## Known gaps

- No replay, sequence number, event ID, client acknowledgment, filtering, heartbeat, or documented retry/backoff implementation.
- Payload `data` is a generic dictionary rather than a discriminated per-event schema; keep consumers tolerant.
- `processing_failed` is emitted for processing exceptions, but startup stale-session recovery does not publish it to clients.
- No WebSocket test currently establishes full frontend reconnect/replay behavior. See `INTEGRATION_TEST_PLAN.md`.
