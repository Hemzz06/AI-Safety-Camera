# Smoke false-positive and incident-window investigation

## Run provenance

- Checkpoint: `D:\AI Safety camera\models\fire_smoke.pt` (configured checkpoint)
- Confidence threshold: 0.25
- Frozen manifest: `data/fire_smoke_eval/manifest.csv` (unchanged)
- Sampling: frame 1 then every 2 frames; one-based original decoded frame numbers
- Verifier: existing policy, minimum 8 distinct detection frames per 30-original-frame window; unchanged
- Inference report: `inference_stride_2/detection_verification_evaluation.json`
- All source videos decoded to their reported frame totals. Evidence images were rendered from the actual model results; inference was not mocked.
- Each run's verifier operated against its own temporary SQLite database. No production DB or WebSocket event path was used.

## Smoke detections by manifest clip

| Clip | Manifest (fire, smoke) | Raw smoke detections | Unique frames | Confidence range | Visual evidence |
|---|---|---:|---:|---:|---|
| `3742-174173818_medium.mp4` | True, False | 34 | 34 | 0.251–0.588 | [`contact sheet`](data\fire_smoke_eval\reports\false_positive_analysis\visual_evidence\3742-174173818_medium\contact_sheet_smoke.jpg) |
| `16436842-hd_1920_1080_24fps.mp4` | False, False | 10 | 10 | 0.294–0.890 | [`contact sheet`](data\fire_smoke_eval\reports\false_positive_analysis\visual_evidence\16436842-hd_1920_1080_24fps\contact_sheet_smoke.jpg) |
| `3068-165796695_medium.mp4` | False, True | 19 | 19 | 0.255–0.741 | [`contact sheet`](data\fire_smoke_eval\reports\false_positive_analysis\visual_evidence\3068-165796695_medium\contact_sheet_smoke.jpg) |

### Visual observations

**Direct observations from the exported full-resolution frames/contact sheets:**

- **Fire-positive, smoke-negative clip:** many smoke boxes span most or nearly all of the frame while a small bright flame burns over a strongly illuminated reflective surface. The boxes often include the orange glow/reflection and background rather than a compact plume.
- **Completely negative clip:** the boxes follow a moving dark lower leg/foot and a ball across gray pavement. Some confidence values are high, up to about 0.890 in this run. These are object/motion regions in the image, not visible smoke in the inspected contact sheet.
- **Smoke-positive clip:** boxes cover broad, irregular gray/white plumes against a dark background. The visual appearance is consistent with the manifest's smoke-positive label.

**Hypotheses, not automatic classifications:**

- The fire-only clip's smoke predictions may be responding to flame glow, reflected light, heat shimmer, or the broad high-contrast illumination. The rendered frames alone do not isolate which visual cue caused the model response.
- The negative clip's predictions may be caused by motion blur and changing shape/contrast of the ball and lower leg. The high confidence does not establish that the detections are smoke.
- The smoke-positive clip is visually plume-like, but this small review does not independently verify the label or establish detector accuracy.

No ambiguous frame was automatically relabeled. Bounding boxes and crops are review aids, not ground-truth decisions.

## Fire incident fragmentation

The stride-2 and stride-1 analyses use their existing genuine inference JSON outputs and the unchanged `EventVerifier` partitioning behavior. The verifier sorts detections by category/frame, starts a window at the first remaining detection, includes detections whose frame delta from that start is less than 30, then begins the next window at the first detection at least 30 frames later. These windows are **non-overlapping**, not sliding/overlapping windows. Each qualifying window with at least eight distinct support frames creates a separate incident.

| Sampling stride | Fire raw rows | Unique fire detection frames | 30-frame partitions | Fire incidents | Partitions below 8 frames | Max gap between consecutive detected frames |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 761 | 603 | 45 | 40 | 5 | 62 |
| 1 | 1535 | 1210 | 45 | 44 | 1 | 52 |

At stride 2, 40 of 45 partitions qualify; at stride 1, 44 of 45 qualify. The inspected fire-positive clip shows a flame through much of the video, while the verifier emits a new incident for each qualifying partition. Detection gaps can also split or thin support within windows. Consequently, 40/44 are verified temporal windows from this single clip, not 40/44 independent physical fire events.

The support-frame sequences, incident IDs/ranges, all windows, and temporal gap statistics are in `fire_incident_window_analysis.json` and `fire_incident_windows.csv`.

## Recommendation for a future design review

To represent a continuous physical event as one event, consider a second event-merging stage that merges same-session/category verified windows when their support ranges are adjacent or separated by a validated maximum gap, while retaining all original detections and window evidence. Prefer a gap defined in elapsed time using video FPS/timestamps rather than an unqualified frame count. Preserve distinct events when a real gap exceeds that chosen interval. Any merge interval needs validation on a larger labeled set; no value is tuned or proposed as validated here.

## Evidence inventory

- `smoke_detection_evidence.json`: all smoke detections, frame numbers, confidences, XYXY boxes, annotated paths, and crop paths.
- `smoke_detection_evidence.csv`: one row per smoke detection.
- `visual_evidence/<clip>/smoke/annotated/`: full-resolution annotated frame images.
- `visual_evidence/<clip>/smoke/crops/`: one crop per detection box.
- `visual_evidence/<clip>/contact_sheet_smoke.jpg`: per-clip review sheet.
- `fire_incident_window_analysis.json` and `fire_incident_windows.csv`: fire event window details for strides 2 and 1.

This investigation covers three clips and is descriptive, not an accuracy claim.
