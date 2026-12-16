
from pathlib import Path

base = Path("datasets/fire_smoke/data")

for split in ["train", "val", "test"]:
    image_dir = base / split / "images"
    label_dir = base / split / "labels"

    if not image_dir.exists() or not label_dir.exists():
        print(f"\n{split.upper()}: Missing folders")
        continue

    images = {
        p.stem for p in image_dir.iterdir()
        if p.suffix.lower() in [".jpg", ".jpeg", ".png"]
    }

    labels = {p.stem for p in label_dir.glob("*.txt")}

    print(f"\n--- {split.upper()} ---")
    print("Images:", len(images))
    print("Labels:", len(labels))
    print("Matching pairs:", len(images & labels))
    print("Images without labels:", len(images - labels))
    print("Labels without images:", len(labels - images))
