from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


EventType = Literal[
    "processing_started", "processing_progress", "processing_completed",
    "processing_failed", "model_readiness", "incident_created",
]


class EventMessage(BaseModel):
    type: EventType
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    session_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
