# Detection and Event Verification Evaluation

- Split: Frozen baseline: the original three-clip manifest.csv. The supplemental expanded_manifest.csv, FIRESENSE clips, and clips marked ambiguous are not included in this split.
- Manifest clips: 3; fully decoded/scored: 3
- Model: `D:\AI Safety camera\models\fire_smoke.pt`
- Classes: `{'smoke': 0, 'fire': 1}`
- Confidence threshold: 0.25
- Sampling: frame 1, then every 5 frames
- Event verification: 8 distinct frames in a 30-frame window (not validated); sampling can provide at most 6 distinct frames/window, reachable: False
- Total sampled frames: 377
- Per-clip processing seconds (sum): 32.790; model inference seconds (sum): 22.327
- Evaluation elapsed seconds: 35.367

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

| Clip | Status | Label (fire, smoke) | Frames sampled | Processing s | Raw detections (fire, smoke) | Verified incidents (fire, smoke) | Confidence ranges |
|---|---|---|---:|---:|---:|---:|---|
| `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` | complete | True, False | 290 / 1446 | 26.121 | 304, 14 | 0, 0 | fire: 0.250–0.857; smoke: 0.259–0.588 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` | complete | False, False | 37 / 183 | 2.861 | 0, 7 | 0, 0 | fire: none; smoke: 0.280–0.554 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4` | complete | False, True | 50 / 250 | 3.809 | 0, 6 | 0, 0 | fire: none; smoke: 0.258–0.595 |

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
