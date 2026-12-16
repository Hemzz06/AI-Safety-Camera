
from pathlib import Path
from PIL import Image, ImageDraw

root = Path("datasets/fire_smoke/data")
labels = root / "test" / "labels"
images = root / "test" / "images"

output = Path("test_review")
output.mkdir(exist_ok=True)

bad_files = [
    "WEB10769", "WEB10770", "WEB10775",
    "WEB10821", "WEB11090", "WEB11598",
    "WEB11600", "WEB11606"
]

extensions = [".jpg", ".jpeg", ".png", ".bmp", ".webp"]

for name in bad_files:
    label_file = labels / f"{name}.txt"

    image_file = next(
        (images / f"{name}{ext}" for ext in extensions
         if (images / f"{name}{ext}").exists()),
        None
    )

    if image_file is None:
        print("Image not found:", name)
        continue

    img = Image.open(image_file).convert("RGB")
    draw = ImageDraw.Draw(img)

    w, h = img.size

    for line in label_file.read_text().splitlines():
        p = line.split()

        if len(p) != 5:
            continue

        cls = int(p[0])
        cx, cy, bw, bh = map(float, p[1:])

        x1 = (cx - bw / 2) * w
        y1 = (cy - bh / 2) * h
        x2 = (cx + bw / 2) * w
        y2 = (cy + bh / 2) * h

        draw.rectangle(
            (x1, y1, x2, y2),
            outline="red",
            width=4
        )

        draw.text(
            (max(0, x1), max(0, y1)),
            "SMOKE" if cls == 0 else "FIRE",
            fill="yellow"
        )

    img.save(output / f"{name}_review.jpg")
    print("Created:", name)

print("\nVISUAL REVIEW COMPLETE")
