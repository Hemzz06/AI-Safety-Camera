# Fire/smoke evaluation clips

Use `expanded_manifest_template.csv` to add future labeled clips. Keep the existing `manifest.csv` unchanged. Add exactly one row per independent video clip; multiple sampled frames from one clip are still one clip and must not become separate manifest rows.

Required evaluator columns are `video_path`, `fire_present`, and `smoke_present`. Use an absolute clip path when possible (relative paths resolve from the manifest's directory). Labels must be the literal values `true` or `false`. `source` and `notes` are provenance/context fields; they do not affect inference or metrics.

| Clip label | `fire_present` | `smoke_present` |
|---|---|---|
| Fire only | `true` | `false` |
| Smoke only | `false` | `true` |
| Fire and smoke | `true` | `true` |
| Neither | `false` | `false` |

For each row, record where the clip came from in `source` and useful context in `notes` (for example, indoor/outdoor, camera/view, or ambiguity). Do not infer labels from model output. Label from review/ground truth, and keep source and usage permissions with the dataset records. The evaluator rejects missing required columns/values, invalid labels, nonexistent files, and duplicate resolved clip paths. It does not alter the manifest when validation fails.

Run validation and evaluation tests from `backend` with:

```powershell
python -m pytest -q tests/test_fire_smoke_evaluation.py
```

The original three-clip manifest remains at `manifest.csv`; the current and candidate model reports remain in their separate `reports/comparison/current` and `reports/comparison/candidate` directories.
