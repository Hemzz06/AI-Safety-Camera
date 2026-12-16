# AI Safety Camera

An integrated computer-vision safety monitor using a normal USB webcam.

## Detectors

- Person detection
- Fire and smoke detection
- Fall detection using pose estimation
- Dangerous-item detection: machete, knife, baseball bat, rifle, and gun

## Setup

```powershell
python -m pip install -r requirements.txt
```

## Integrated web application

Install the backend dependencies, then install the frontend dependencies:

```powershell
python -m pip install -r backend/requirements.txt
cd frontend
npm ci
cd ..
```

Start both services with:

```powershell
.\start_project.ps1
```

For the classroom presentation, double-click `RUN_PROJECT.bat`. It opens separate backend/frontend windows and launches the dashboard automatically.

The dashboard opens at `http://127.0.0.1:5173`; the backend API and Swagger documentation are at `http://127.0.0.1:8001/docs`.

The integrated dashboard supports person, fire, smoke, fall, machete, knife, baseball bat, rifle, and gun detections. Camera permission is requested by the browser only when Live Monitoring is started.

## Camera test

```powershell
python camera_test.py
```

## Run the integrated program

```powershell
python safety_cam.py
```

Press `q` in the camera window to stop.

The program uses camera index `0` and the DirectShow backend first for faster USB webcam startup. Model paths are resolved relative to this project folder, so the command can be launched from any directory.

## Accuracy behavior

Fire/smoke and dangerous-item alerts require confirmation across multiple frames. Fall detection uses pose confidence, body orientation, and consecutive-frame confirmation to reduce false alarms.
