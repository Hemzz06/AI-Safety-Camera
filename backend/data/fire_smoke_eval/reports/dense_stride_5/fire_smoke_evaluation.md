# Fire and Smoke Clip Evaluation

- Clips: 3
- Model: `D:\AI Safety camera\models\fire_smoke.pt`
- Confidence threshold: 0.25
- Sampling: first frame, then every 5 frames

## Clip-level metrics

| Class | TP | FP | TN | FN | Precision | Recall | F1 |
|---|---:|---:|---:|---:|---:|---:|---:|
| fire | 1 | 0 | 2 | 0 | 1.0000 | 1.0000 | 1.0000 |
| smoke | 1 | 2 | 0 | 0 | 0.3333 | 1.0000 | 0.5000 |

## Per-video results

| Video | Truth (fire, smoke) | Prediction (fire, smoke) | Frames sampled | Detections |
|---|---|---|---:|---:|
| `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4` | True, False | True, True | 290 / 1446 | 318 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4` | False, False | False, True | 37 / 183 | 7 |
| `D:\AI Safety camera\backend\data\fire_smoke_eval\smoke\3068-165796695_medium.mp4` | False, True | False, True | 50 / 250 | 6 |

Detection details (category, confidence, pixel bbox, one-based frame number) are in the JSON report.

## False-positive clips

- `D:\AI Safety camera\backend\data\fire_smoke_eval\fire\3742-174173818_medium.mp4`: smoke
- `D:\AI Safety camera\backend\data\fire_smoke_eval\negative\16436842-hd_1920_1080_24fps.mp4`: smoke

This evaluation is exploratory and uses a small clip set; do not infer reliable detection performance from it.
