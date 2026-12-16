"""Isolated WebSocket inference path for browser-originated webcam JPEG frames."""

import asyncio
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import cv2
import numpy as np
from fastapi import WebSocket

from app.database.repository import LiveCameraRepository
from app.services.model_manager import ModelManager


class LiveCameraService:
    def __init__(self, repository: LiveCameraRepository, models: ModelManager, *,
                 max_connections: int = 4, max_sessions: int = 8,
                 max_frame_bytes: int = 4 * 1024 * 1024,
                 max_dimension: int = 1280, max_fps: float = 2.0):
        self.repository=repository; self.models=models
        self.max_connections=max_connections; self.max_sessions=max_sessions
        self.max_frame_bytes=max_frame_bytes; self.max_dimension=max_dimension
        self.max_fps=max_fps
        self._active: set[str]=set(); self._connected: set[str]=set()
        self._lock=threading.RLock()

    @staticmethod
    def _now(): return datetime.now(timezone.utc).isoformat()

    def create(self) -> dict[str, Any]:
        for name in ("person_detector", "fire_smoke_detector", "dangerous_item_detector", "fall_detector"):
            state=self.models.get(name)
            if state is None or not state.ready or state.model is None:
                raise RuntimeError(f"{name} unavailable: {state.error if state else 'not registered'}")
        with self._lock:
            if len(self._active)>=self.max_sessions: raise OverflowError("Live camera session limit reached")
            session_id=str(uuid.uuid4())
            row=self.repository.create(session_id,self._now())
            self._active.add(session_id)
            return row

    def stop(self, session_id: str):
        with self._lock:
            row=self.repository.get(session_id)
            if row is None:return None
            if row["status"]=="active": self.repository.set_status(session_id,"stopped",self._now())
            self._active.discard(session_id)
            return self.repository.get(session_id)

    async def handle(self, websocket: WebSocket, session_id: str):
        row=self.repository.get(session_id)
        if row is None or row["status"]!="active":
            await websocket.close(code=4404,reason="Live camera session not active")
            return
        with self._lock:
            if session_id in self._connected:
                await websocket.close(code=4409,reason="Session already connected")
                return
            if len(self._connected)>=self.max_connections:
                await websocket.close(code=4429,reason="Live camera connection limit reached")
                return
            self._connected.add(session_id)
        await websocket.accept()
        expected_binary=False; metadata=None; last_sequence=0; last_processed_at=0.0
        try:
            while True:
                message=await websocket.receive()
                if message.get("type")=="websocket.disconnect": break
                session=self.repository.get(session_id)
                if session is None or session["status"]!="active":
                    await websocket.close(code=4410,reason="Live camera session is no longer active")
                    break
                if not expected_binary:
                    if message.get("text") is None:
                        raise ValueError("Expected JSON frame metadata before each binary JPEG")
                    import json
                    metadata=json.loads(message["text"])
                    self._validate_metadata(metadata,last_sequence)
                    expected_binary=True
                    continue
                payload=message.get("bytes")
                if payload is None: raise ValueError("Expected binary JPEG after metadata")
                if len(payload)>self.max_frame_bytes: raise ValueError("JPEG frame exceeds configured byte limit")
                started=time.perf_counter()
                image=cv2.imdecode(np.frombuffer(payload,dtype=np.uint8),cv2.IMREAD_COLOR)
                if image is None: raise ValueError("Invalid JPEG frame")
                height,width=image.shape[:2]
                if width!=metadata["width"] or height!=metadata["height"]:
                    raise ValueError("JPEG dimensions do not match frame metadata")
                if max(width,height)>self.max_dimension: raise ValueError("Frame exceeds configured maximum dimensions")
                now_monotonic=time.monotonic()
                if now_monotonic-last_processed_at < 1.0/self.max_fps:
                    await websocket.send_json({"type":"frame_skipped","session_id":session_id,
                        "sequence":metadata["sequence"],"reason":"maximum_fps"})
                    last_sequence=metadata["sequence"];metadata=None;expected_binary=False
                    continue
                person=self.models.get("person_detector").model.detect(image,frame_number=metadata["sequence"])
                fire_smoke=self.models.get("fire_smoke_detector").model.detect(image,frame_number=metadata["sequence"])
                dangerous_items=self.models.get("dangerous_item_detector").model.detect(image,frame_number=metadata["sequence"])
                falls=self.models.get("fall_detector").model.detect(image,frame_number=metadata["sequence"])
                detections=[]
                for item in person+fire_smoke+dangerous_items+falls:
                    bbox=[max(0.0,min(float(width if i%2==0 else height),float(v))) for i,v in enumerate(item["bbox"])]
                    detections.append({"category":item["category"],"confidence":item["confidence"],"bbox":bbox,
                        "frame_sequence":metadata["sequence"],"frame_timestamp":metadata["capture_timestamp"],
                        "processing_ms":round((time.perf_counter()-started)*1000,3)})
                processing_ms=round((time.perf_counter()-started)*1000,3)
                last_processed_at=time.monotonic()
                self.repository.persist_result(session_id,metadata["sequence"],metadata["capture_timestamp"],
                    width,height,detections,processing_ms,self._now())
                await websocket.send_json({"type":"frame_result","session_id":session_id,
                    "sequence":metadata["sequence"],"capture_timestamp":metadata["capture_timestamp"],
                    "width":width,"height":height,"processing_ms":processing_ms,"detections":detections})
                last_sequence=metadata["sequence"]; metadata=None; expected_binary=False
        except Exception as exc:
            try: await websocket.send_json({"type":"error","message":str(exc),"sequence":metadata.get("sequence") if metadata else None})
            except Exception: pass
            try: await websocket.close(code=4400,reason="Invalid frame or inference failure")
            except Exception: pass
            self.repository.set_status(session_id,"failed",self._now(),str(exc))
            with self._lock:self._active.discard(session_id)
        finally:
            with self._lock:self._connected.discard(session_id)
            row=self.repository.get(session_id)
            if row and row["status"]=="active":
                self.repository.set_status(session_id,"stopped",self._now())
                with self._lock:self._active.discard(session_id)

    def _validate_metadata(self, metadata: dict, last_sequence: int):
        required={"sequence","capture_timestamp","width","height","mime_type"}
        if not isinstance(metadata,dict) or not required.issubset(metadata):
            raise ValueError("Frame metadata requires sequence, capture_timestamp, width, height, mime_type")
        if not isinstance(metadata["sequence"],int) or metadata["sequence"]<=last_sequence:
            raise ValueError("Frame sequence must be an increasing integer")
        if not isinstance(metadata["width"],int) or not isinstance(metadata["height"],int) or min(metadata["width"],metadata["height"])<1:
            raise ValueError("Frame dimensions must be positive integers")
        if max(metadata["width"],metadata["height"])>self.max_dimension:
            raise ValueError("Frame exceeds configured maximum dimensions")
        if metadata["mime_type"]!="image/jpeg": raise ValueError("Only image/jpeg frames are accepted")
        try: datetime.fromisoformat(metadata["capture_timestamp"].replace("Z","+00:00"))
        except (ValueError,AttributeError): raise ValueError("capture_timestamp must be ISO-8601")
