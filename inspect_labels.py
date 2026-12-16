
from pathlib import Path
from collections import Counter

base = Path("datasets/fire_smoke/data")
class_counts = Counter()
malformed = 0
empty_files = 0
total_files = 0

for split in ["train", "val", "test"]:
    label_dir = base / split / "labels"

    for file in label_dir.glob("*.txt"):
        total_files += 1
        lines = file.read_text().splitlines()

        if not lines:
            empty_files += 1
            continue

        for line in lines:
            parts = line.split()

            if len(parts) != 5:
                malformed += 1
                continue

            try:
                class_id = int(parts[0])
                coords = [float(x) for x in parts[1:]]

                if class_id < 0 or not all(
                    0 <= x <= 1 for x in coords
                ):
                    malformed += 1
                    continue

                class_counts[class_id] += 1

            except ValueError:
                malformed += 1

print("\n--- ANNOTATION INSPECTION ---")
print("Label files:", total_files)
print("Empty label files:", empty_files)
print("Malformed annotation rows:", malformed)
print("\nObject counts by class ID:")

for class_id, count in sorted(class_counts.items()):
    print(f"Class {class_id}: {count} objects")
