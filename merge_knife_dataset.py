from pathlib import Path
import shutil

project = Path(__file__).resolve().parent
source = project / "external_knife_dataset"
target = project / "datasets" / "Dangerous Items"

for split in ("train", "val"):
    source_images = source / "images" / split
    source_labels = source / "labels" / split
    target_images = target / "images" / split
    target_labels = target / "labels" / split
    target_images.mkdir(parents=True, exist_ok=True)
    target_labels.mkdir(parents=True, exist_ok=True)

    for image in sorted(source_images.glob("*.jpg")):
        source_label = source_labels / f"{image.stem}.txt"
        output_stem = f"external_knife_{image.stem}"
        output_image = target_images / f"{output_stem}.jpg"
        output_label = target_labels / f"{output_stem}.txt"

        knife_lines = []
        if source_label.exists():
            for line in source_label.read_text().splitlines():
                fields = line.split()
                # External dataset: 0=person, 1=knife.
                # Existing dataset: 1=knife; ignore person boxes.
                if len(fields) == 5 and fields[0] == "1":
                    knife_lines.append("1 " + " ".join(fields[1:]))

        shutil.copy2(image, output_image)
        output_label.write_text("\n".join(knife_lines) + ("\n" if knife_lines else ""))

print("Merged labeled knife images and phone/background hard-negatives.")
