# Detection and Event Verification Evaluation

- Split: Frozen baseline: the original three-clip manifest.csv. The supplemental expanded_manifest.csv, FIRESENSE clips, and clips marked ambiguous are not included in this split.
- Manifest clips: 3; fully decoded/scored: 3
- Model: `D:\AI Safety camera\models\fire_smoke.pt`
- Classes: `{'smoke': 0, 'fire': 1}`
- Confidence threshold: 0.25
- Sampling: frame 1, then every 2 frames
- Event verification: 8 distinct frames in a 30-frame window (not validated); sampling can provide at most 15 distinct frames/window, reachable: True
- Total sampled frames: 940
- Per-clip processing seconds (sum): 92.756; model inference seconds (sum): 74.327
- Evaluation elapsed seconds: 95.664

## Raw detector results

| Class | Positive | Negative | TP | FP | FN | TN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 1 | 2 | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 | 1.000 |
| smoke | 1 | 2 | 1 | 2 | 0 | 0 | 0.333 | 1.000 | 0.000 | 0.500 |

## Verified incident results

| Class | Positive | Negative | TP | FP | FN | TN | Precision | Recall | Specificity | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| fire | 1 | 2 | 1 | 0 | 0 | 2 | 1.000 | 1.000 | 1.000 | 1.000 |
| smoke | 1 | 2 | 1 | 2 | 0 | 0 | 0.333 | 1.000 | 0.000 | 0.500 |

## Per-clip results

| Clip | Status | Label (fire, smoke) | Frames sampled | Processing s | Raw detections (fire, smoke) | Verified incidents (fire, smoke) | Confidence ranges |
|---|---|---|---:|---:|---:|---:|---|
| `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` | complete | True, False | 723 / 1446 | 70.723 | 761, 34 | 40, 1 | fire: 0.250–0.868; smoke: 0.251–0.588 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` | complete | False, False | 92 / 183 | 9.300 | 0, 10 | 0, 1 | fire: none; smoke: 0.294–0.890 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4` | complete | False, True | 125 / 250 | 12.733 | 0, 19 | 0, 1 | fire: none; smoke: 0.255–0.741 |

## False incidents on negative clips

- **fire:** none
- **smoke:** `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` (1); `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` (1)

## Positive clips missed after verification

- **fire:** none
- **smoke:** none

## Incomplete or excluded clips

None.

## Notes

- Clip-level metrics use only clips decoded completely; incomplete and failed clips remain listed but are excluded.
- Frame-window settings are not validated and do not establish real-world accuracy.
- The manifest contains few independent clips; sampled frames are not independent evaluation samples.
