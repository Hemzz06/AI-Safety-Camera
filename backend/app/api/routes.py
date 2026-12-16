from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from app.schemas.events import EventMessage
from app.schemas.incidents import Incident, IncidentCreate
from app.schemas.sessions import ProcessRequest, SessionStatus
from app.services.video_annotator import VideoAnnotationError, VideoSourceNotFound
from app.services.video_service import SessionNotCompletedError, SessionNotFoundError


def build_router(app) -> APIRouter:
    router = APIRouter()

    @router.get("/health")
    def health():
        return {"status": "ok", "service": "ai-safety-camera"}

    @router.get("/models")
    def models():
        return {"models": app.state.model_manager.status()}

    @router.post("/models/{name}/load")
    def load_model(name: str):
        try:
            state = app.state.model_manager.load(name)
        except KeyError:
            raise HTTPException(404, "Model is not registered")
        app.state.events.publish(EventMessage(type="model_readiness", data={"name": name, "ready": state.ready, "error": state.error}))
        if not state.ready:
            raise HTTPException(503, {"message": "Model failed to load", "error": state.error})
        return {"name": name, "ready": True}

    @router.post("/videos", status_code=201)
    async def upload_video(file: UploadFile = File(...)):
        filename = Path(file.filename or "").name
        if Path(filename).suffix.lower() != ".mp4" or file.content_type not in ("video/mp4", "application/octet-stream"):
            raise HTTPException(415, "Only MP4 video uploads are supported")
        destination = app.state.settings.video_directory / f"{__import__('uuid').uuid4()}.mp4"
        size = 0
        try:
            with destination.open("wb") as target:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > app.state.settings.max_upload_bytes:
                        raise HTTPException(413, "Uploaded video exceeds the configured size limit")
                    target.write(chunk)
            if size == 0:
                raise HTTPException(400, "Uploaded video is empty")
            return {"video_id": destination.stem, "filename": filename, "size_bytes": size, "path": str(destination)}
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        finally:
            await file.close()

    @router.post("/sessions", status_code=202, response_model=SessionStatus)
    def start_session(payload: ProcessRequest, background_tasks: BackgroundTasks):
        try:
            video_id = str(UUID(payload.video_id))
        except ValueError:
            raise HTTPException(400, "video_id must be a valid upload ID")
        path = app.state.settings.video_directory / f"{video_id}.mp4"
        if not path.is_file():
            raise HTTPException(404, "Uploaded video was not found")
        session = app.state.video_service.create_session(path, source_filename=path.name)
        options = payload.model_dump(exclude={"video_id"})
        background_tasks.add_task(app.state.video_service.process, session["session_id"], options=options)
        return session

    @router.get("/sessions/{session_id}", response_model=SessionStatus)
    def session_status(session_id: str):
        session = app.state.video_service.get(session_id)
        if not session:
            raise HTTPException(404, "Session was not found")
        return session

    @router.get("/sessions/{session_id}/profile")
    def session_video_profile(session_id: str, limit: int = Query(1000, ge=1, le=10000),
                              offset: int = Query(0, ge=0)):
        session = app.state.video_service.get(session_id)
        if not session:
            raise HTTPException(404, "Session was not found")
        return {
            "session_id": session_id,
            "video_profile": session.get("video_profile") or None,
            "frame_timestamps": app.state.video_sessions.frame_timestamps(
                session_id, limit=limit, offset=offset
            ),
            "frame_timestamp_count": app.state.video_sessions.frame_timestamp_count(session_id),
        }

    @router.get("/sessions/{session_id}/annotated-video", response_class=FileResponse)
    def annotated_video(session_id: str):
        try:
            path, detection_counts = app.state.video_service.annotated_video(session_id)
        except SessionNotFoundError:
            raise HTTPException(404, "Session was not found")
        except SessionNotCompletedError as exc:
            raise HTTPException(409, str(exc))
        except VideoSourceNotFound as exc:
            raise HTTPException(404, str(exc))
        except VideoAnnotationError as exc:
            raise HTTPException(422, str(exc))
        detection_total = sum(detection_counts.values())
        note = "" if detection_total else "No supported detections; returned a copy with no boxes."
        return FileResponse(
            path, media_type="video/mp4", filename=f"{session_id}.annotated.mp4",
            headers={"X-Detection-Count": str(detection_total),
                     "X-Person-Detection-Count": str(detection_counts["person"]),
                     "X-Fire-Detection-Count": str(detection_counts["fire"]),
                     "X-Smoke-Detection-Count": str(detection_counts["smoke"]),
                     "X-Annotation-Note": note},
        )

    @router.post("/sessions/{session_id}/stop", response_model=SessionStatus)
    def stop_session(session_id: str):
        session = app.state.video_service.stop(session_id)
        if not session:
            raise HTTPException(404, "Session was not found")
        return session

    @router.post("/incidents", response_model=Incident, status_code=201)
    def create_incident(payload: IncidentCreate):
        incident = app.state.incidents.create(payload.model_dump())
        app.state.events.publish(EventMessage(type="incident_created", session_id=incident["session_id"], data=incident))
        return incident

    @router.get("/incidents", response_model=list[Incident])
    def list_incidents(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        return app.state.incidents.list(limit, offset)

    class ReviewUpdate(BaseModel):
        review_status: str

    @router.patch("/incidents/{incident_id}/review", response_model=Incident)
    def update_incident(incident_id: int, payload: ReviewUpdate):
        if payload.review_status not in {"pending", "reviewed", "dismissed"}:
            raise HTTPException(422, "Invalid review status")
        row = app.state.incidents.update_status(incident_id, payload.review_status)
        if not row:
            raise HTTPException(404, "Incident was not found")
        return row

    @router.websocket("/ws/events")
    async def websocket_events(websocket: WebSocket):
        await app.state.events.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            app.state.events.disconnect(websocket)

    @router.post("/live-camera/sessions", status_code=201)
    def create_live_camera_session():
        try:
            return app.state.live_camera_service.create()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc))
        except OverflowError as exc:
            raise HTTPException(429, str(exc))

    @router.get("/live-camera/sessions/{session_id}")
    def live_camera_status(session_id: str):
        row=app.state.live_camera_repository.get(session_id)
        if row is None: raise HTTPException(404,"Live camera session was not found")
        return row

    @router.get("/live-camera/sessions/{session_id}/detections")
    def live_camera_detections(session_id: str):
        row=app.state.live_camera_repository.get(session_id)
        if row is None: raise HTTPException(404,"Live camera session was not found")
        return {"session_id":session_id,"detections":app.state.live_camera_repository.detections(session_id)}

    @router.post("/live-camera/sessions/{session_id}/stop")
    def stop_live_camera_session(session_id: str):
        row=app.state.live_camera_service.stop(session_id)
        if row is None: raise HTTPException(404,"Live camera session was not found")
        return row

    @router.websocket("/ws/live-camera/{session_id}")
    async def live_camera_frames(websocket: WebSocket, session_id: str):
        await app.state.live_camera_service.handle(websocket,session_id)

    @router.get("/live-camera", response_class=HTMLResponse, include_in_schema=False)
    def live_camera_test_page():
        path=Path(__file__).resolve().parents[2]/"static"/"live-camera.html"
        if not path.is_file(): raise HTTPException(404,"Live camera development page is missing")
        html=path.read_text(encoding="utf-8")
        config=app.state.settings
        html=(html.replace("__MAX_FPS__",str(config.live_camera_max_fps))
              .replace("__JPEG_QUALITY__",str(config.live_camera_jpeg_quality/100))
              .replace("__MAX_DIMENSION__",str(config.live_camera_max_dimension)))
        return HTMLResponse(html)

    return router
