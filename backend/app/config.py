from pathlib import Path
from urllib.parse import urlsplit

import json
import os


DEFAULT_CORS_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]


def parse_cors_origins(raw: str) -> list[str]:
    """Parse an explicit JSON list of browser origins; wildcard origins are unsafe here."""
    try:
        value = json.loads(raw)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("SAFETY_CAMERA_CORS_ORIGINS must be a JSON array of HTTP(S) origins") from exc
    if not isinstance(value, list):
        raise ValueError("SAFETY_CAMERA_CORS_ORIGINS must be a JSON array of HTTP(S) origins")

    origins = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or item.strip() == "*":
            raise ValueError("CORS origins must be explicit HTTP(S) origins; wildcard is not allowed")
        origin = item.strip()
        try:
            parsed = urlsplit(origin)
            valid_port = parsed.port is None or 1 <= parsed.port <= 65535
        except ValueError as exc:
            raise ValueError(f"Invalid CORS origin: {origin}") from exc
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or not valid_port or
                parsed.username is not None or parsed.password is not None or
                parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError(f"Invalid CORS origin: {origin}")
        normalized = origin[:-1] if origin.endswith("/") else origin
        if normalized not in origins:
            origins.append(normalized)
    return origins
from dataclasses import dataclass, field


@dataclass
class Settings:
    app_name: str = "AI Safety Camera API"
    database_path: Path = Path("data/incidents.sqlite3")
    video_directory: Path = Path("data/videos")
    # These paths are relative to the integrated project root.  They point to
    # the weights already trained/provided in this workspace.
    person_model_path: Path = Path("yolov8n.pt")
    fire_smoke_model_path: Path = Path("runs/detect/train/weights/best.pt")
    dangerous_item_model_path: Path = Path("runs/detect/weapon_final/weights/best.pt")
    pose_model_path: Path = Path("yolo11n-pose.pt")
    dangerous_item_confidence_threshold: float = 0.50
    fall_confidence_threshold: float = 0.45
    person_confidence_threshold: float = 0.25
    fire_smoke_confidence_threshold: float = 0.25
    person_model_input_size: int = 640
    incident_verification_min_frames: int = 8
    incident_verification_window_frames: int = 30
    max_upload_bytes: int = 500 * 1024 * 1024
    live_camera_max_fps: float = 2.0
    live_camera_jpeg_quality: int = 75
    live_camera_max_dimension: int = 1280
    live_camera_max_frame_bytes: int = 4 * 1024 * 1024
    live_camera_max_connections: int = 4
    live_camera_max_sessions: int = 8
    cors_origins: list[str] = field(default_factory=lambda: DEFAULT_CORS_ORIGINS.copy())

    @classmethod
    def from_environment(cls) -> "Settings":
        prefix = "SAFETY_CAMERA_"
        defaults = cls()
        return cls(
            app_name=os.getenv(prefix + "APP_NAME", defaults.app_name),
            database_path=Path(os.getenv(prefix + "DATABASE_PATH", str(defaults.database_path))),
            video_directory=Path(os.getenv(prefix + "VIDEO_DIRECTORY", str(defaults.video_directory))),
            person_model_path=Path(os.getenv(prefix + "PERSON_MODEL_PATH", str(defaults.person_model_path))),
            fire_smoke_model_path=Path(os.getenv(prefix + "FIRE_SMOKE_MODEL_PATH", str(defaults.fire_smoke_model_path))),
            person_confidence_threshold=float(os.getenv(prefix + "PERSON_CONFIDENCE_THRESHOLD", defaults.person_confidence_threshold)),
            fire_smoke_confidence_threshold=float(os.getenv(prefix + "FIRE_SMOKE_CONFIDENCE_THRESHOLD", defaults.fire_smoke_confidence_threshold)),
            person_model_input_size=int(os.getenv(prefix + "PERSON_MODEL_INPUT_SIZE", defaults.person_model_input_size)),
            incident_verification_min_frames=int(os.getenv(
                prefix + "INCIDENT_VERIFICATION_MIN_FRAMES", defaults.incident_verification_min_frames)),
            incident_verification_window_frames=int(os.getenv(
                prefix + "INCIDENT_VERIFICATION_WINDOW_FRAMES", defaults.incident_verification_window_frames)),
            max_upload_bytes=int(os.getenv(prefix + "MAX_UPLOAD_BYTES", defaults.max_upload_bytes)),
            live_camera_max_fps=float(os.getenv(prefix + "LIVE_CAMERA_MAX_FPS", defaults.live_camera_max_fps)),
            live_camera_jpeg_quality=int(os.getenv(prefix + "LIVE_CAMERA_JPEG_QUALITY", defaults.live_camera_jpeg_quality)),
            live_camera_max_dimension=int(os.getenv(prefix + "LIVE_CAMERA_MAX_DIMENSION", defaults.live_camera_max_dimension)),
            live_camera_max_frame_bytes=int(os.getenv(prefix + "LIVE_CAMERA_MAX_FRAME_BYTES", defaults.live_camera_max_frame_bytes)),
            live_camera_max_connections=int(os.getenv(prefix + "LIVE_CAMERA_MAX_CONNECTIONS", defaults.live_camera_max_connections)),
            live_camera_max_sessions=int(os.getenv(prefix + "LIVE_CAMERA_MAX_SESSIONS", defaults.live_camera_max_sessions)),
            cors_origins=parse_cors_origins(os.getenv(prefix + "CORS_ORIGINS", json.dumps(defaults.cors_origins))),
        )


settings = Settings.from_environment()
