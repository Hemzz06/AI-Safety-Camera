from ultralytics import YOLO
import torch
import cv2
import time
import winsound

model = YOLO("yolo11n-pose.pt")
device = 0 if torch.cuda.is_available() else "cpu"
cap = cv2.VideoCapture(0, cv2.CAP_MSMF)
last_alert = 0
fall_frames = 0

if not cap.isOpened():
    print("Camera could not be opened")
    raise SystemExit

print("Fall detection started. Press q to stop.")

while True:
    ret, frame = cap.read()
    if not ret:
        break

    results = model.predict(frame, conf=0.35, imgsz=640, device=device, verbose=False)
    annotated = results[0].plot()
    possible_fall = False

    if results[0].boxes is not None:
        for box in results[0].boxes.xyxy.cpu().tolist():
            x1, y1, x2, y2 = box
            width = max(x2 - x1, 1)
            height = max(y2 - y1, 1)
            if width > height * 1.60:
                possible_fall = True
                break

    fall_frames = fall_frames + 1 if possible_fall else max(fall_frames - 2, 0)
    fall_detected = fall_frames >= 15

    if fall_detected:
        cv2.putText(annotated, "WARNING: POSSIBLE FALL", (20, 45),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, (0, 0, 255), 3)
        if time.time() - last_alert > 3:
            winsound.Beep(1000, 500)
            last_alert = time.time()

    cv2.imshow("AI SAFETY CAMERA - FALL DETECTION", annotated)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()
print("Fall detection stopped.")
