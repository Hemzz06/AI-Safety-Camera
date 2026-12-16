# Detection and Event Verification Evaluation

- Split: Frozen baseline: the original three-clip manifest.csv. The supplemental expanded_manifest.csv, FIRESENSE clips, and clips marked ambiguous are not included in this split.
- Manifest clips: 3; fully decoded/scored: 3
- Model: `D:\AI Safety camera\models\fire_smoke.pt`
- Classes: `{'smoke': 0, 'fire': 1}`
- Confidence threshold: 0.25
- Inference mode: tiled
- Sampling: frame 1, then every 5 frames
- Tiles processed: 2262; frames tiled: 377; full-frame fallbacks: 0
- Event verification: 8 distinct frames in a 30-frame window (not validated); sampling can provide at most 6 distinct frames/window, reachable: False
- Total sampled frames: 377
- Per-clip processing seconds (sum): 181.642; model inference seconds (sum): 153.608
- Evaluation elapsed seconds: 181.725

## Raw detector results

| Class | Positive | Negative | TP | FP | FN | TN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 1 | 2 | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 | 1.000 |
| smoke | 1 | 2 | 1 | 2 | 0 | 0 | 0.333 | 1.000 | 0.000 | 0.500 |

## Verified incident results

| Class | Positive | Negative | TP | FP | FN | TN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 1 | 2 | 0 | 0 | 1 | 2 | undefined | 0.000 | 1.000 | 0.000 |
| smoke | 1 | 2 | 0 | 0 | 1 | 2 | undefined | 0.000 | 1.000 | 0.000 |

## Per-clip results

| Clip | Status | Resolution | FPS | Duration s | Decoded / sampled | Tiles | Fire / smoke detections | Confidence ranges | Processing s | Example frame |
|---|---|---|---:|---:|---:|---:|---:|---|---:|---|
| `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` (True, False) | complete | 1280x720 | 25.0 | 57.84 | 1446 / 290 | 1740 | 704 / 453 | fire: 0.250–0.829; smoke: 0.252–0.934 | 140.119 | D:\AI Safety camera\backend\data\fire_smoke_eval\reports\resolution_tiling\tiled\annotated_examples\3742-174173818_medium\tiled_frame_000051.jpg |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` (False, False) | complete | 1280x720 | 24.0 | 7.625 | 183 / 37 | 222 | 0 / 12 | fire: none; smoke: 0.344–0.807 | 17.497 | D:\AI Safety camera\backend\data\fire_smoke_eval\reports\resolution_tiling\tiled\annotated_examples\16436842-hd_1920_1080_24fps\tiled_frame_000066.jpg |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4` (False, True) | complete | 1280x720 | 25.0 | 10.0 | 250 / 50 | 300 | 0 / 56 | fire: none; smoke: 0.264–0.881 | 24.026 | D:\AI Safety camera\backend\data\fire_smoke_eval\reports\resolution_tiling\tiled\annotated_examples\3068-165796695_medium\tiled_frame_000081.jpg |

## False incidents on negative clips

- **fire:** none
- **smoke:** none

## Positive clips missed after verification

- **fire:** `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4`
- **smoke:** `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4`

## Incomplete or excluded clips

None.

## Notes

- Clip-level metrics use only clips decoded completely; incomplete and failed clips remain listed but are excluded.
- Frame-window settings are not validated and do not establish real-world accuracy.
- The manifest contains few independent clips; sampled frames are not independent evaluation samples.
