# Detection and Event Verification Evaluation

- Split: Frozen baseline: the original three-clip manifest.csv. The supplemental expanded_manifest.csv, FIRESENSE clips, and clips marked ambiguous are not included in this split.
- Manifest clips: 3; fully decoded/scored: 3
- Model: `D:\AI Safety camera\models\fire_smoke.pt`
- Classes: `{'smoke': 0, 'fire': 1}`
- Confidence threshold: 0.25
- Sampling: frame 1, then every 1 frames
- Event verification: 8 distinct frames in a 30-frame window (not validated); sampling can provide at most 30 distinct frames/window, reachable: True
- Total sampled frames: 1879
- Per-clip processing seconds (sum): 210.131; model inference seconds (sum): 179.242
- Evaluation elapsed seconds: 212.764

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
| `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` | complete | True, False | 1446 / 1446 | 166.681 | 1535, 73 | 44, 5 | fire: 0.250–0.868; smoke: 0.250–0.588 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` | complete | False, False | 183 / 183 | 16.827 | 0, 22 | 0, 1 | fire: none; smoke: 0.280–0.890 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4` | complete | False, True | 250 / 250 | 26.623 | 0, 37 | 0, 2 | fire: none; smoke: 0.255–0.741 |

## False incidents on negative clips

- **fire:** none
- **smoke:** `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` (5); `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` (1)

## Positive clips missed after verification

- **fire:** none
- **smoke:** none

## Incomplete or excluded clips

None.

## Notes

- Clip-level metrics use only clips decoded completely; incomplete and failed clips remain listed but are excluded.
- Frame-window settings are not validated and do not establish real-world accuracy.
- The manifest contains few independent clips; sampled frames are not independent evaluation samples.
