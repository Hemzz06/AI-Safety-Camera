
from pathlib import Path

base = Path("datasets/fire_smoke/data")
bad_count = 0

for split in ["train", "val", "test"]:
    folder = base / split / "labels"

    for file in folder.glob("*.txt"):
        for n, line in enumerate(file.read_text().splitlines(), 1):
            parts = line.split()
            reason = None

            if len(parts) != 5:
                reason = "Expected 5 values"
            else:
                try:
                    class_id = int(parts[0])
                    x, y, w, h = map(float, parts[1:])

                    if class_id not in (0, 1):
                        reason = "Unexpected class ID"
                    elif not all(0 <= v <= 1 for v in (x, y, w, h)):
                        reason = "Coordinate outside 0-1"
                    elif w <= 0 or h <= 0:
                        reason = "Invalid box dimensions"

                except ValueError:
                    reason = "Invalid numeric value"

            if reason:
                bad_count += 1
                print(f"{split}/{file.name}, line {n}: {reason}")
                print("  ", line)

print("\nTotal problematic rows:", bad_count)
