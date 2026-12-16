
import cv2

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

print("Testing Windows camera connection...")

cap = open_camera(CAMERA_INDEX)

if cap is None or not cap.isOpened():
    print(f"Camera {CAMERA_INDEX} could not be opened")
    raise SystemExit(1)

print("Camera opened successfully!")

while True:
    ret, frame = cap.read()

    if not ret:
        print("Unable to receive frame")
        break

    cv2.imshow("Phone Camera Test", frame)

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
