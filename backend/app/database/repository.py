import sqlite3
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class IncidentRepository:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS incidents (
                incident_id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                confidence REAL,
                timestamp TEXT NOT NULL,
                session_id TEXT,
                evidence_reference TEXT,
                review_status TEXT NOT NULL DEFAULT 'pending',
                mode TEXT NOT NULL CHECK(mode IN ('simulation','live'))
            )""")
            columns = {row[1] for row in db.execute("PRAGMA table_info(incidents)")}
            if "verification_key" not in columns:
                db.execute("ALTER TABLE incidents ADD COLUMN verification_key TEXT")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS idx_incidents_verification_key
                ON incidents(verification_key) WHERE verification_key IS NOT NULL""")
            # Additive link table: pre-existing incident rows and their review state remain intact.
            db.execute("""CREATE TABLE IF NOT EXISTS incident_detection_links (
                incident_id INTEGER NOT NULL REFERENCES incidents(incident_id) ON DELETE CASCADE,
                detection_id INTEGER NOT NULL REFERENCES frame_detections(detection_id) ON DELETE CASCADE,
                PRIMARY KEY (incident_id, detection_id)
            )""")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create(self, values: dict[str, Any]) -> dict[str, Any]:
        values = dict(values)
        values["timestamp"] = values["timestamp"].isoformat()
        with self._connect() as db:
            cursor = db.execute("""INSERT INTO incidents
                (category, confidence, timestamp, session_id, evidence_reference, review_status, mode)
                VALUES (:category, :confidence, :timestamp, :session_id, :evidence_reference, :review_status, :mode)""", values)
            row = db.execute("SELECT * FROM incidents WHERE incident_id=?", (cursor.lastrowid,)).fetchone()
            return dict(row)

    def create_verified(self, values: dict[str, Any], *, verification_key: str,
                        detection_ids: list[int]) -> tuple[dict[str, Any], bool]:
        """Create one deduplicated verified incident and link its raw evidence."""
        values = dict(values)
        timestamp = values["timestamp"]
        values["timestamp"] = timestamp.isoformat() if hasattr(timestamp, "isoformat") else str(timestamp)
        with self._connect() as db:
            cursor = db.execute("""INSERT OR IGNORE INTO incidents
                (category, confidence, timestamp, session_id, evidence_reference,
                 review_status, mode, verification_key)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (values["category"], values.get("confidence"), values["timestamp"],
                 values.get("session_id"), values.get("evidence_reference"),
                 values.get("review_status", "pending"), values.get("mode", "simulation"),
                 verification_key))
            created = cursor.rowcount == 1
            row = db.execute("SELECT * FROM incidents WHERE verification_key=?", (verification_key,)).fetchone()
            if row is None:
                raise RuntimeError("Verified incident could not be retrieved after insert")
            db.executemany("""INSERT OR IGNORE INTO incident_detection_links
                (incident_id, detection_id) VALUES (?, ?)""",
                [(row["incident_id"], int(detection_id)) for detection_id in detection_ids])
            return dict(row), created

    def supporting_detection_ids(self, incident_id: int) -> list[int]:
        with self._connect() as db:
            rows = db.execute("""SELECT detection_id FROM incident_detection_links
                WHERE incident_id=? ORDER BY detection_id""", (incident_id,)).fetchall()
            return [int(row["detection_id"]) for row in rows]

    def list(self, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("SELECT * FROM incidents ORDER BY timestamp DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
            return [dict(row) for row in rows]

    def update_status(self, incident_id: int, status: str) -> dict[str, Any] | None:
        with self._connect() as db:
            db.execute("UPDATE incidents SET review_status=? WHERE incident_id=?", (status, incident_id))
            row = db.execute("SELECT * FROM incidents WHERE incident_id=?", (incident_id,)).fetchone()
            return dict(row) if row else None


class VideoSessionRepository:
    """Persistent job/session metadata and per-frame detector results."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as db:
            # Additive initialization only: the existing incidents table and rows are untouched.
            db.execute("""CREATE TABLE IF NOT EXISTS video_sessions (
                session_id TEXT PRIMARY KEY,
                source_filename TEXT NOT NULL,
                video_path TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('queued','processing','completed','failed','stopped')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                progress REAL NOT NULL DEFAULT 0,
                total_frames INTEGER NOT NULL DEFAULT 0,
                frames_processed INTEGER NOT NULL DEFAULT 0,
                person_detection_count INTEGER NOT NULL DEFAULT 0,
                fire_detection_count INTEGER NOT NULL DEFAULT 0,
                smoke_detection_count INTEGER NOT NULL DEFAULT 0,
                last_detections_json TEXT NOT NULL DEFAULT '[]',
                annotated_video_path TEXT,
                error TEXT,
                video_profile_json TEXT NOT NULL DEFAULT '{}',
                processing_config_json TEXT NOT NULL DEFAULT '{}'
            )""")
            session_columns = {row[1] for row in db.execute("PRAGMA table_info(video_sessions)")}
            if "video_profile_json" not in session_columns:
                db.execute("ALTER TABLE video_sessions ADD COLUMN video_profile_json TEXT NOT NULL DEFAULT '{}'")
            if "processing_config_json" not in session_columns:
                db.execute("ALTER TABLE video_sessions ADD COLUMN processing_config_json TEXT NOT NULL DEFAULT '{}'")
            db.execute("""CREATE TABLE IF NOT EXISTS frame_detections (
                detection_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES video_sessions(session_id) ON DELETE CASCADE,
                frame_number INTEGER NOT NULL CHECK(frame_number >= 1),
                category TEXT NOT NULL,
                confidence REAL NOT NULL CHECK(confidence >= 0 AND confidence <= 1),
                bbox_json TEXT NOT NULL
            )""")
            db.execute("""CREATE INDEX IF NOT EXISTS idx_frame_detections_session_frame
                ON frame_detections(session_id, frame_number, detection_id)""")
            db.execute("""CREATE TABLE IF NOT EXISTS video_frame_timestamps (
                session_id TEXT NOT NULL REFERENCES video_sessions(session_id) ON DELETE CASCADE,
                frame_number INTEGER NOT NULL CHECK(frame_number >= 1),
                timestamp_seconds REAL NOT NULL,
                timestamp_source TEXT NOT NULL,
                timestamp_status TEXT NOT NULL DEFAULT 'valid',
                timestamp_value_text TEXT,
                PRIMARY KEY (session_id, frame_number)
            )""")
            timestamp_columns = {row[1] for row in db.execute("PRAGMA table_info(video_frame_timestamps)")}
            if "timestamp_status" not in timestamp_columns:
                db.execute("ALTER TABLE video_frame_timestamps ADD COLUMN timestamp_status TEXT NOT NULL DEFAULT 'valid'")
            if "timestamp_value_text" not in timestamp_columns:
                db.execute("ALTER TABLE video_frame_timestamps ADD COLUMN timestamp_value_text TEXT")

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def create(self, session: dict[str, Any]) -> dict[str, Any]:
        with self._connection() as db:
            db.execute("""INSERT INTO video_sessions
                (session_id, source_filename, video_path, status, created_at, updated_at,
                 progress, last_detections_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (session["session_id"], session["source_filename"], session["video_path"],
                 session["status"], session["created_at"], session["updated_at"],
                 session["progress"], json.dumps(session["last_detections"])))
        return self.get(session["session_id"])

    def set_status(self, session_id: str, status: str, *, error: str | None = None,
                   updated_at: str, progress: float | None = None) -> None:
        terminal = status in {"completed", "failed", "stopped"}
        with self._connection() as db:
            db.execute("""UPDATE video_sessions
                SET status=?, error=?, updated_at=?,
                    started_at=CASE WHEN ?='processing' THEN COALESCE(started_at, ?) ELSE started_at END,
                    completed_at=CASE WHEN ? THEN ? ELSE completed_at END,
                    progress=COALESCE(?, progress)
                WHERE session_id=?""",
                (status, error, updated_at, status, updated_at, int(terminal), updated_at,
                 progress, session_id))

    def recover_interrupted(self, *, error: str, updated_at: str) -> int:
        """Fail only jobs left processing by a prior server process.

        The conditional update makes recovery idempotent and leaves terminal
        sessions and their frame detections untouched.
        """
        with self._connection() as db:
            cursor = db.execute("""UPDATE video_sessions
                SET status='failed', error=?, updated_at=?,
                    completed_at=COALESCE(completed_at, ?)
                WHERE status='processing'""", (error, updated_at, updated_at))
            return cursor.rowcount

    def set_total_frames(self, session_id: str, total_frames: int, updated_at: str) -> None:
        with self._connection() as db:
            db.execute("UPDATE video_sessions SET total_frames=?, updated_at=? WHERE session_id=?",
                       (max(0, int(total_frames)), updated_at, session_id))

    def record_frame(self, session_id: str, *, frame_number: int, detections: list[dict[str, Any]],
                     progress: float, frames_processed: int, person_detection_count: int,
                     fire_detection_count: int, smoke_detection_count: int,
                     updated_at: str, timestamp_seconds: float | None = None,
                     timestamp_source: str = "unavailable",
                     timestamp_status: str = "valid",
                     timestamp_value_text: str | None = None) -> None:
        """Commit one decoded frame's genuine detections and job counters atomically."""
        with self._connection() as db:
            if timestamp_seconds is not None or timestamp_status == "missing":
                db.execute("""INSERT OR REPLACE INTO video_frame_timestamps
                    (session_id, frame_number, timestamp_seconds, timestamp_source,
                     timestamp_status, timestamp_value_text)
                    VALUES (?, ?, ?, ?, ?, ?)""",
                    (session_id, int(frame_number),
                     float(timestamp_seconds) if timestamp_seconds is not None else 0.0,
                     str(timestamp_source), str(timestamp_status),
                     timestamp_value_text if timestamp_value_text is not None else
                     (repr(float(timestamp_seconds)) if timestamp_seconds is not None else None)))
            for detection in detections:
                db.execute("""INSERT INTO frame_detections
                    (session_id, frame_number, category, confidence, bbox_json)
                    VALUES (?, ?, ?, ?, ?)""",
                    (session_id, int(detection["frame_number"]), detection["category"],
                     float(detection["confidence"]), json.dumps(detection["bbox"])))
            cursor = db.execute("""UPDATE video_sessions SET
                    progress=?, frames_processed=?, person_detection_count=?,
                    fire_detection_count=?, smoke_detection_count=?,
                    last_detections_json=?, updated_at=?
                WHERE session_id=?""",
                (float(progress), int(frames_processed), int(person_detection_count),
                 int(fire_detection_count), int(smoke_detection_count),
                 json.dumps(detections), updated_at, session_id))
            if cursor.rowcount != 1:
                raise KeyError(f"Video session was not found: {session_id}")

    def set_annotated_video_path(self, session_id: str, path: str, updated_at: str) -> None:
        with self._connection() as db:
            db.execute("UPDATE video_sessions SET annotated_video_path=?, updated_at=? WHERE session_id=?",
                       (path, updated_at, session_id))

    def set_video_profile(self, session_id: str, profile: dict[str, Any], updated_at: str) -> None:
        with self._connection() as db:
            db.execute("UPDATE video_sessions SET video_profile_json=?, updated_at=? WHERE session_id=?",
                       (json.dumps(profile), updated_at, session_id))

    def set_processing_config(self, session_id: str, config: dict[str, Any]) -> None:
        with self._connection() as db:
            db.execute("UPDATE video_sessions SET processing_config_json=? WHERE session_id=?",
                       (json.dumps(config), session_id))

    def record_frame_timestamp(self, session_id: str, frame_number: int,
                               timestamp_seconds: float | None, timestamp_source: str,
                               timestamp_status: str = "valid",
                               timestamp_value_text: str | None = None) -> None:
        with self._connection() as db:
            db.execute("""INSERT OR REPLACE INTO video_frame_timestamps
                (session_id, frame_number, timestamp_seconds, timestamp_source,
                 timestamp_status, timestamp_value_text)
                VALUES (?, ?, ?, ?, ?, ?)""",
                (session_id, int(frame_number),
                 float(timestamp_seconds) if timestamp_seconds is not None else 0.0,
                 str(timestamp_source), str(timestamp_status),
                 timestamp_value_text if timestamp_value_text is not None else
                 (repr(float(timestamp_seconds)) if timestamp_seconds is not None else None)))

    def frame_timestamps(self, session_id: str, *, limit: int = 1000,
                         offset: int = 0) -> list[dict[str, Any]]:
        with self._connection() as db:
            rows = db.execute("""SELECT frame_number, timestamp_seconds, timestamp_source,
                    timestamp_status, timestamp_value_text
                FROM video_frame_timestamps WHERE session_id=? ORDER BY frame_number LIMIT ? OFFSET ?""",
                (session_id, int(limit), int(offset))).fetchall()
            return [{**dict(row),
                     "timestamp_seconds": (None if row["timestamp_status"] == "missing"
                                           else row["timestamp_seconds"])} for row in rows]

    def frame_timestamp_count(self, session_id: str) -> int:
        with self._connection() as db:
            row = db.execute("SELECT COUNT(*) FROM video_frame_timestamps WHERE session_id=?",
                             (session_id,)).fetchone()
            return int(row[0])

    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._connection() as db:
            row = db.execute("SELECT * FROM video_sessions WHERE session_id=?", (session_id,)).fetchone()
            if row is None:
                return None
            session = dict(row)
            try:
                session["video_profile"] = json.loads(session.pop("video_profile_json", "{}"))
            except (TypeError, json.JSONDecodeError):
                session["video_profile"] = {}
            try:
                session["processing_config"] = json.loads(session.pop("processing_config_json", "{}"))
            except (TypeError, json.JSONDecodeError):
                session["processing_config"] = {}
            detection_rows = db.execute("""SELECT d.frame_number, d.category, d.confidence, d.bbox_json,
                    t.timestamp_seconds, t.timestamp_source, t.timestamp_status, t.timestamp_value_text
                FROM frame_detections d LEFT JOIN video_frame_timestamps t
                    ON t.session_id=d.session_id AND t.frame_number=d.frame_number
                WHERE d.session_id=? ORDER BY d.detection_id""", (session_id,)).fetchall()
            session["detections"] = [
                {"category": item["category"], "confidence": item["confidence"],
                 "bbox": json.loads(item["bbox_json"]), "frame_number": item["frame_number"],
                 "timestamp_seconds": (None if item["timestamp_status"] == "missing"
                                       else item["timestamp_seconds"]),
                 "timestamp_source": item["timestamp_source"],
                 "timestamp_status": item["timestamp_status"],
                 "timestamp_value_text": item["timestamp_value_text"],
                 "coordinate_space": "original_decoded_frame_pixels"}
                for item in detection_rows
            ]
            session["last_detections"] = json.loads(session.pop("last_detections_json"))
            return session

    def detection_records(self, session_id: str) -> list[dict[str, Any]]:
        """Return stored raw detections with their stable database IDs."""
        with self._connection() as db:
            rows = db.execute("""SELECT d.detection_id, d.session_id, d.frame_number, d.category,
                    d.confidence, d.bbox_json, t.timestamp_seconds, t.timestamp_source,
                    t.timestamp_status, t.timestamp_value_text
                FROM frame_detections d LEFT JOIN video_frame_timestamps t
                    ON t.session_id=d.session_id AND t.frame_number=d.frame_number
                WHERE d.session_id=? ORDER BY d.category, d.frame_number, d.detection_id""",
                (session_id,)).fetchall()
            return [{"detection_id": row["detection_id"], "session_id": row["session_id"],
                     "frame_number": row["frame_number"], "category": row["category"],
                     "confidence": row["confidence"], "bbox": json.loads(row["bbox_json"]),
                     "timestamp_seconds": (None if row["timestamp_status"] == "missing"
                                           else row["timestamp_seconds"]),
                     "timestamp_source": row["timestamp_source"],
                     "timestamp_status": row["timestamp_status"],
                     "timestamp_value_text": row["timestamp_value_text"],
                     "coordinate_space": "original_decoded_frame_pixels"}
                    for row in rows]

    def completed_session_ids(self) -> list[str]:
        with self._connection() as db:
            rows = db.execute("SELECT session_id FROM video_sessions WHERE status='completed'").fetchall()
            return [str(row["session_id"]) for row in rows]


class LiveCameraRepository:
    """Separate persistence for browser camera sessions and genuine frame results."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS live_camera_sessions (
                session_id TEXT PRIMARY KEY, source_type TEXT NOT NULL DEFAULT 'live_camera',
                status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                stopped_at TEXT, last_sequence INTEGER NOT NULL DEFAULT 0, error TEXT
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS live_camera_detections (
                detection_id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL REFERENCES live_camera_sessions(session_id),
                sequence INTEGER NOT NULL, capture_timestamp TEXT NOT NULL,
                width INTEGER NOT NULL, height INTEGER NOT NULL,
                category TEXT NOT NULL, confidence REAL NOT NULL,
                bbox_json TEXT NOT NULL, processing_ms REAL NOT NULL,
                UNIQUE(session_id, sequence, category, bbox_json)
            )""")

    def create(self, session_id: str, now: str) -> dict[str, Any]:
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO live_camera_sessions(session_id,status,created_at,updated_at) VALUES(?,?,?,?)",
                       (session_id, "active", now, now))
        return self.get(session_id)

    def get(self, session_id: str) -> dict[str, Any] | None:
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT * FROM live_camera_sessions WHERE session_id=?", (session_id,)).fetchone()
            if row is None:
                return None
            result = dict(row)
            result["detection_count"] = db.execute(
                "SELECT COUNT(*) FROM live_camera_detections WHERE session_id=?", (session_id,)
            ).fetchone()[0]
            return result

    def set_status(self, session_id: str, status: str, now: str, error: str | None = None) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE live_camera_sessions SET status=?,updated_at=?,stopped_at=CASE WHEN ?='stopped' THEN ? ELSE stopped_at END,error=? WHERE session_id=?",
                       (status, now, status, now, error, session_id))

    def persist_result(self, session_id: str, sequence: int, capture_timestamp: str,
                       width: int, height: int, detections: list[dict[str, Any]],
                       processing_ms: float, now: str) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE live_camera_sessions SET last_sequence=?,updated_at=? WHERE session_id=?",
                       (sequence, now, session_id))
            db.executemany("""INSERT OR IGNORE INTO live_camera_detections
                (session_id,sequence,capture_timestamp,width,height,category,confidence,bbox_json,processing_ms)
                VALUES(?,?,?,?,?,?,?,?,?)""", [
                (session_id, sequence, capture_timestamp, width, height, row["category"],
                 row["confidence"], json.dumps(row["bbox"]), processing_ms) for row in detections
            ])

    def detections(self, session_id: str) -> list[dict[str, Any]]:
        with sqlite3.connect(self.path) as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM live_camera_detections WHERE session_id=? ORDER BY sequence,detection_id", (session_id,)).fetchall()
            return [{**dict(row), "bbox": json.loads(row["bbox_json"])} for row in rows]

    def recover_interrupted(self, now: str) -> int:
        """Fail live sessions left active by a prior server process."""
        with sqlite3.connect(self.path) as db:
            cursor = db.execute("""UPDATE live_camera_sessions
                SET status='failed', updated_at=?, error='Live camera connection interrupted by server restart'
                WHERE status='active'""", (now,))
            return int(cursor.rowcount)
