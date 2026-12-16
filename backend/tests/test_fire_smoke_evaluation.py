import csv

import pytest

from app.tools.evaluate_fire_smoke import calculate_metrics, read_manifest


def test_calculate_metrics_at_clip_level():
    metrics = calculate_metrics(
        truth=[True, True, False, False],
        predictions=[True, False, True, False],
    )

    assert metrics == {
        "tp": 1, "fp": 1, "tn": 1, "fn": 1,
        "precision": 0.5, "recall": 0.5, "f1": 0.5,
    }


def test_calculate_metrics_marks_undefined_class_ratios():
    metrics = calculate_metrics(truth=[False, False], predictions=[False, False])

    assert metrics["tn"] == 2
    assert metrics["tp"] == metrics["fp"] == metrics["fn"] == 0
    assert metrics["precision"] is None
    assert metrics["recall"] is None
    assert metrics["f1"] is None


def _write_manifest(path, video_path, fire="false", smoke="false"):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["video_path", "fire_present", "smoke_present"])
        writer.writerow([str(video_path), fire, smoke])


def test_read_manifest_resolves_and_validates_absolute_video_paths(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"not decoded by manifest validation")
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, clip, "true", "false")

    entries = read_manifest(manifest)

    assert len(entries) == 1
    assert entries[0].video_path == clip.resolve()
    assert entries[0].fire_present is True
    assert entries[0].smoke_present is False


@pytest.mark.parametrize("label", ["yes", "1", "falsehood", "TRUE"])
def test_read_manifest_rejects_non_boolean_labels(tmp_path, label):
    clip = tmp_path / "clip.mp4"
    clip.touch()
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, clip, fire=label)

    with pytest.raises(ValueError, match="must be exactly true or false"):
        read_manifest(manifest)


def test_read_manifest_rejects_missing_video_path(tmp_path):
    manifest = tmp_path / "manifest.csv"
    _write_manifest(manifest, tmp_path / "missing.mp4")

    with pytest.raises(FileNotFoundError, match="video file does not exist"):
        read_manifest(manifest)


def test_read_manifest_rejects_missing_columns(tmp_path):
    manifest = tmp_path / "manifest.csv"
    manifest.write_text("path,fire,smoke\nx.mp4,false,false\n", encoding="utf-8")

    with pytest.raises(ValueError, match="missing required columns"):
        read_manifest(manifest)


def test_read_manifest_rejects_missing_row_fields(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.touch()
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        f"video_path,fire_present,smoke_present\n{clip},true,\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing required field 'smoke_present'"):
        read_manifest(manifest)


def test_read_manifest_rejects_duplicate_clips_even_with_relative_alias(tmp_path):
    clip = tmp_path / "clip.mp4"
    clip.touch()
    manifest = tmp_path / "manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["video_path", "fire_present", "smoke_present", "source", "notes"])
        writer.writerow([str(clip), "false", "false", "camera A", "daytime"])
        writer.writerow(["clip.mp4", "true", "false", "camera A", "duplicate path"])

    with pytest.raises(ValueError, match=r"duplicate video clip.*row 2"):
        read_manifest(manifest)
