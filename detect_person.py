
from ultralytics import YOLO
import torch
import cv2
import time

print("Loading YOLOv8 Nano...")
model = YOLO("yolov8n.pt")

device = 0 if torch.cuda.is_available() else "cpu"
print("Using device:", device)

cap = cv2.VideoCapture(0, cv2.CAP_MSMF)

if not cap.isOpened():
    print("DroidCam connection failed!")
    exit()

print("AI Person Detection Started!")

while True:
    ret, frame = cap.read()

    if not ret:
        print("Camera frame unavailable")
        break

    start = time.time()

    results = model.predict(
        source=frame,
        classes=[0],
        conf=0.25,
        imgsz=640,
        device=device,
        verbose=False
    )

    annotated_frame = results[0].plot()

    fps = 1 / max(time.time() - start, 0.001)

    cv2.putText(
        annotated_frame,
        f"FPS: {fps:.1f}",
        (20, 40),
        cv2.FONT_HERSHEY_SIMPLEX,
        1,
        (0, 255, 0),
        2
    )

    cv2.imshow(
        "AI SAFETY CAMERA - PERSON DETECTION",
        annotated_frame
    )

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()

print("Detection stopped.")
