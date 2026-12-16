from typing import Literal

from pydantic import BaseModel, Field, model_validator


DetectionCategory = Literal["person", "fire", "smoke", "machete", "knife", "baseball bat", "rifle", "gun", "fall"]
SessionStatusValue = Literal["queued", "processing", "completed", "failed", "stopped"]


class FrameDetection(BaseModel):
    category: DetectionCategory
    confidence: float = Field(ge=0, le=1)
    bbox: list[float] = Field(min_length=4, max_length=4)
    frame_number: int = Field(ge=1)
    timestamp_seconds: float | None = Field(default=None, ge=0)
    timestamp_source: str | None = None
    timestamp_status: Literal["first", "monotonic", "duplicate", "non_monotonic", "missing", "valid"] | None = None
    timestamp_value_text: str | None = None
    coordinate_space: str = "original_decoded_frame_pixels"


class ProcessRequest(BaseModel):
    video_id: str
    sampling_mode: Literal["frame_stride", "elapsed_time"] = "frame_stride"
    frame_stride: int = Field(default=1, ge=1)
    elapsed_interval_seconds: float | None = Field(default=None, gt=0)
    verification_mode: Literal["frame", "timestamp"] = "frame"
    timestamp_min_observations: int | None = Field(default=None, ge=1)
    timestamp_verification_duration_seconds: float | None = Field(default=None, gt=0)
    timestamp_max_gap_seconds: float | None = Field(default=None, gt=0)
    timestamp_consolidation_gap_seconds: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def validate_experimental_options(self):
        if self.sampling_mode == "elapsed_time" and self.elapsed_interval_seconds is None:
            raise ValueError("elapsed_interval_seconds is required for elapsed_time sampling")
        if self.verification_mode == "timestamp":
            required = {
                "timestamp_min_observations": self.timestamp_min_observations,
                "timestamp_verification_duration_seconds": self.timestamp_verification_duration_seconds,
                "timestamp_max_gap_seconds": self.timestamp_max_gap_seconds,
            }
            missing = [name for name, value in required.items() if value is None]
            if missing:
                raise ValueError("Timestamp verification requires: " + ", ".join(missing))
        return self


class SessionStatus(BaseModel):
    session_id: str
    source_filename: str
    video_path: str
    status: SessionStatusValue
    progress: float = Field(ge=0, le=1)
    total_frames: int = Field(ge=0)
    frames_processed: int = Field(ge=0)
    person_detection_count: int = Field(ge=0)
    fire_detection_count: int = Field(ge=0)
    smoke_detection_count: int = Field(ge=0)
    detections: list[FrameDetection]
    last_detections: list[FrameDetection]
    annotated_video_path: str | None = None
    error: str | None = None
    created_at: str
    updated_at: str
    started_at: str | None = None
    completed_at: str | None = None
    video_profile: dict | None = None
