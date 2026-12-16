# Timestamp-aware sampling and verification comparison

- Checkpoint: `D:\AI Safety camera\models\fire_smoke.pt`
- Confidence threshold: 0.25
- Sampling: Frame 1 and every 5 decoded frames. vs Every 5 times each clip's median positive PTS step; first valid PTS is the sampling origin.
- Frame verifier: 8 frames in 30 frames (existing policy).
- Timestamp verifier: 8 observations; per-clip window and gap values are derived from observed PTS and existing frame defaults; not validated.
- No source videos, model weights, thresholds, frozen labels, or production database rows were changed.

## Clip-level comparison

| Clip | Actual size | Decoded | Frame samples | Elapsed samples | Raw fire/smoke (frame) | Raw fire/smoke (elapsed) | Incidents: frame verifier (frame/elapsed) | Incidents: timestamp verifier (frame/elapsed) | Max timestamp observations/window (frame/elapsed) | Derived window / max gap (s) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `3742-174173818_medium.mp4` | 1280x720 | 1446 | 290 | 290 | 304/14 | 304/14 | 0/0 / 0/0 | 0/0 / 0/0 | 6/6 | 1.1999999999999744 / 0.19999999999999574 |
| `16436842-hd_1920_1080_24fps.mp4` | 1280x720 | 183 | 37 | 37 | 0/7 | 0/7 | 0/0 / 0/0 | 0/0 / 0/0 | 7/7 | 1.2500000000000022 / 0.2083333333333337 |
| `3068-165796695_medium.mp4` | 1280x720 | 250 | 50 | 50 | 0/6 | 0/6 | 0/0 / 0/0 | 0/0 / 0/0 | 7/7 | 1.200000000000001 / 0.20000000000000018 |

## Raw detector metrics by sampling policy

| Sampling | Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| frame_based | fire | 1 | 0 | 2 | 0 | 1.000 | 1.000 | 1.000 | 1.000 |
| frame_based | smoke | 1 | 2 | 0 | 0 | 0.333 | 1.000 | 0.000 | 0.500 |
| timestamp_based | fire | 1 | 0 | 2 | 0 | 1.000 | 1.000 | 1.000 | 1.000 |
| timestamp_based | smoke | 1 | 2 | 0 | 0 | 0.333 | 1.000 | 0.000 | 0.500 |

## Clip-level metrics by verifier

Metrics use clips as independent units; this three-clip split is exploratory only.

### frame_stride_plus_frame_verifier

| Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |
| smoke | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |

### frame_stride_plus_timestamp_verifier

| Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |
| smoke | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |

### elapsed_time_plus_frame_verifier

| Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |
| smoke | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |

### elapsed_time_plus_timestamp_verifier

| Class | TP | FP | TN | FN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |
| smoke | 0 | 0 | 2 | 1 | undefined | 0.000 | 1.000 | 0.000 |

## Timestamp anomaly handling

Per-frame raw timestamp values, provenance, status, sampled frame numbers, skipped intervals, large PTS gaps, and raw detections are in JSON. Frame numbers are one-based decoded-frame indices; bounding boxes are in original decoded-frame pixels. Missing timestamps are null and are not reconstructed from FPS. Duplicate/non-monotonic timestamps are retained as records but break timestamp-sampling/verifier tracks. No missing frames are synthesized.

The experimental event consolidator joins consecutive qualifying windows of the same category only when their PTS gap is within the derived maximum-gap setting. All underlying raw detections remain persisted and linked as evidence. Existing production frame-based verification remains available and is not replaced.
