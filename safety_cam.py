from ultralytics import YOLO
import torch
import cv2
import time
import winsound
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent

CAMERA_INDEX = 0  # Normal USB webcam; DroidCam is not used

def open_camera(index):
    # DirectShow usually opens USB webcams faster on Windows.
    for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY):
        cap = cv2.VideoCapture(index, backend)
        if cap.isOpened():
            print(f"Using normal USB webcam at camera index {index}")
            return cap
        cap.release()
    return None

model = YOLO(str(PROJECT_DIR / "runs/detect/train/weights/best.pt"))
dangerous_item_model = YOLO(str(PROJECT_DIR / "runs/detect/weapon_final/weights/best.pt"))
person_model = YOLO(str(PROJECT_DIR / "yolov8n.pt"))
pose_model = YOLO(str(PROJECT_DIR / "yolo11n-pose.pt"))
device = 0 if torch.cuda.is_available() else "cpu"

cap = open_camera(CAMERA_INDEX)
last_alert = 0
fall_frames = 0
fire_frames = 0
dangerous_item_frames = 0
frame_count = 0
fall_detected = False

if cap is None or not cap.isOpened():
    print("Camera could not be opened")
    exit()

print("Fire/smoke detection started. Press q to stop.")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    frame_count += 1

    results = model.predict(
        frame,
        conf=0.25,
        imgsz=416,
        device=device,
        verbose=False
    )

    person_results = person_model.predict(
        frame,
        classes=[0],
        conf=0.25,
        imgsz=416,
        device=device,
        verbose=False
    )

    dangerous_item_results = dangerous_item_model.predict(
        frame,
        conf=0.50,
        imgsz=416,
        device=device,
        verbose=False
    )

    if frame_count % 3 == 0:
        pose_results = pose_model.predict(
            frame,
            conf=0.45,
            imgsz=416,
            device=device,
            verbose=False
        )

        possible_fall = False
        if pose_results[0].boxes is not None:
            for box in pose_results[0].boxes.xyxy.cpu().tolist():
                x1, y1, x2, y2 = box
                width = max(x2 - x1, 1)
                height = max(y2 - y1, 1)
                if width > height * 1.85:
                    possible_fall = True
                    break

        fall_frames = fall_frames + 1 if possible_fall else max(fall_frames - 1, 0)
        fall_detected = fall_frames >= 20

    fire_candidate = len(results[0].boxes) > 0
    dangerous_item_candidate = len(dangerous_item_results[0].boxes) > 0
    fire_frames = fire_frames + 1 if fire_candidate else max(fire_frames - 1, 0)
    dangerous_item_frames = (
        dangerous_item_frames + 1
        if dangerous_item_candidate else max(dangerous_item_frames - 1, 0)
    )

    annotated = person_results[0].plot()
    annotated = results[0].plot(img=annotated)
    annotated = dangerous_item_results[0].plot(img=annotated)
    fire_smoke_detected = fire_frames >= 3
    dangerous_item_detected = dangerous_item_frames >= 3
    detected = fire_smoke_detected or dangerous_item_detected or fall_detected

    if detected:
        if dangerous_item_detected:
            warning = "WARNING: DANGEROUS ITEM DETECTED"
        elif fall_detected:
            warning = "WARNING: FALL DETECTED"
        else:
            warning = "WARNING: FIRE/SMOKE DETECTED"
        font = cv2.FONT_HERSHEY_SIMPLEX
        font_scale = 0.65
        thickness = 2
        (text_width, text_height), _ = cv2.getTextSize(
            warning, font, font_scale, thickness
        )
        cv2.rectangle(
            annotated, (10, 10), (min(text_width + 25, annotated.shape[1] - 5), 55),
            (0, 0, 0), -1
        )
        cv2.putText(annotated, warning, (18, 42),
                    font, font_scale, (0, 0, 255), thickness)
        if time.time() - last_alert > 3:
            winsound.Beep(1200, 500)
            last_alert = time.time()

    cv2.imshow("AI SAFETY CAMERA - FIRE SMOKE", annotated)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
