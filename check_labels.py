
from pathlib import Path

root = Path("datasets/fire_smoke/data")

for split in ["train", "val", "test"]:
    if split != "test":
        continue

    folder = root / split / "labels"
    errors = 0

    for file in folder.glob("*.txt"):
        for line_no, line in enumerate(
            file.read_text().splitlines(), start=1
        ):
            parts = line.split()

            try:
                assert len(parts) == 5, "Expected 5 values"

                class_id = int(parts[0])
                assert class_id in (0, 1), "Invalid class ID"

                values = [float(x) for x in parts[1:]]
                assert all(0 <= x <= 1 for x in values), "Value outside 0-1"

            except (ValueError, AssertionError) as e:
                errors += 1
                print("\nFile:", file)
                print("Line:", line_no)
                print("Content:", repr(line))
                print("Problem:", e)

    print("\nTotal invalid annotations:", errors)
