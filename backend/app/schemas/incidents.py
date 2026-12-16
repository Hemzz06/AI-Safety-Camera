from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class IncidentCreate(BaseModel):
    category: str = Field(min_length=1, max_length=100)
    confidence: float | None = Field(default=None, ge=0, le=1)
    timestamp: datetime
    session_id: str | None = None
    evidence_reference: str | None = None
    review_status: Literal["pending", "reviewed", "dismissed"] = "pending"
    mode: Literal["simulation", "live"] = "simulation"


class Incident(IncidentCreate):
    incident_id: int
