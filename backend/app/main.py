from contextlib import asynccontextmanager
import logging
from pathlib import Path
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import build_router
from app.config import Settings, settings
from app.database.repository import IncidentRepository, LiveCameraRepository, VideoSessionRepository
from app.services.event_hub import EventHub
from app.services.event_verifier import EventVerifier
from app.services.fire_smoke_detector import FireSmokeDetector
from app.services.model_manager import ModelManager
from app.services.person_detector import YOLOv8PersonDetector
from app.services.video_service import VideoService
from app.services.live_camera_service import LiveCameraService
from app.services.generic_detector import GenericYOLODetector
from app.services.fall_detector import FallDetector

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
PROJECT_ROOT = Path(__file__).resolve().parents[2]


def resolve_project_path(path: Path) -> Path:
    """Resolve relative model paths from the repository root, independent of cwd."""
    path = Path(path)
    return path.resolve() if path.is_absolute() else (PROJECT_ROOT / path).resolve()


def create_app(config: Settings | None = None) -> FastAPI:
    config = config or settings

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        config.video_directory.mkdir(parents=True, exist_ok=True)
        application.state.settings = config
        application.state.events = EventHub()
        application.state.model_manager = ModelManager()
        application.state.model_manager.register(
            "person_detector",
            lambda: YOLOv8PersonDetector.load(
                resolve_project_path(config.person_model_path),
                input_size=config.person_model_input_size,
                confidence_threshold=config.person_confidence_threshold,
            ),
        )
        application.state.model_manager.register(
            "fire_smoke_detector",
            lambda: FireSmokeDetector.load(
                resolve_project_path(config.fire_smoke_model_path),
                input_size=config.person_model_input_size,
                confidence_threshold=config.fire_smoke_confidence_threshold,
            ),
        )
        application.state.model_manager.register(
            "dangerous_item_detector",
            lambda: GenericYOLODetector.load(
                resolve_project_path(config.dangerous_item_model_path),
                input_size=config.person_model_input_size,
                confidence_threshold=config.dangerous_item_confidence_threshold,
                required_categories={"machete", "knife", "baseball bat", "rifle", "gun"},
            ),
        )
        application.state.model_manager.register(
            "fall_detector",
            lambda: FallDetector.load(resolve_project_path(config.pose_model_path), config.fall_confidence_threshold),
        )
        # A missing/invalid checkpoint stays explicitly unavailable. Startup remains usable.
        for model_name in ("person_detector", "fire_smoke_detector", "dangerous_item_detector", "fall_detector"):
            logger.info("Loading model: %s", model_name)
            state = application.state.model_manager.load(model_name)
            logger.info("Model %s ready=%s error=%s", model_name, state.ready, state.error)
        application.state.incidents = IncidentRepository(config.database_path)
        application.state.video_sessions = VideoSessionRepository(config.database_path)
        application.state.live_camera_repository = LiveCameraRepository(config.database_path)
        application.state.live_camera_repository.recover_interrupted(
            datetime.now(timezone.utc).isoformat(),
        )
        application.state.video_sessions.recover_interrupted(
            error="Processing interrupted by server restart",
            updated_at=datetime.now(timezone.utc).isoformat(),
        )
        application.state.event_verifier = EventVerifier(
            min_support_frames=config.incident_verification_min_frames,
            window_frames=config.incident_verification_window_frames,
        )
        application.state.video_service = VideoService(
            config.video_directory, application.state.events, application.state.model_manager,
            application.state.video_sessions, application.state.incidents,
            application.state.event_verifier,
        )
        application.state.video_service.verify_completed_sessions()
        application.state.live_camera_service = LiveCameraService(
            application.state.live_camera_repository, application.state.model_manager,
            max_connections=config.live_camera_max_connections,
            max_sessions=config.live_camera_max_sessions,
            max_frame_bytes=config.live_camera_max_frame_bytes,
            max_dimension=config.live_camera_max_dimension,
            max_fps=config.live_camera_max_fps,
        )
        yield

    application = FastAPI(title=config.app_name, version="0.1.0", lifespan=lifespan)
    application.add_middleware(CORSMiddleware, allow_origins=config.cors_origins, allow_credentials=True,
                               allow_methods=["*"], allow_headers=["*"])

    @application.exception_handler(RequestValidationError)
    async def validation_error_handler(_request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors()})

    @application.exception_handler(Exception)
    async def internal_error_handler(_request: Request, exc: Exception):
        logger.exception("Unhandled API error", exc_info=exc)
        return JSONResponse(status_code=500, content={"detail": "Internal server error"})

    application.include_router(build_router(application), prefix="/api")
    return application


app = create_app()
