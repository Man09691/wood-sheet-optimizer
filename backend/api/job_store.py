"""Thread-safe in-memory job store preserving previous valid layouts on cancel."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import tempfile
import threading
from typing import Literal

from backend.models.schemas import NestJobRequest, NestJobResponse


@dataclass
class JobRecord:
    job_id: str
    job_status: Literal["running", "completed", "cancelled", "failed"]
    request: NestJobRequest
    cancel_event: threading.Event = field(default_factory=threading.Event)
    result: NestJobResponse | None = None
    error: str | None = None
    previous_valid_job_id: str | None = None


class JobStore:
    """Manages active/completed nesting jobs and isolated temp export directories."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._last_valid_job_id: str | None = None
        self.export_root = Path(tempfile.mkdtemp(prefix="woodnest_exports_"))

    def create_job(self, job_id: str, request: NestJobRequest) -> JobRecord:
        with self._lock:
            rec = JobRecord(
                job_id=job_id,
                job_status="running",
                request=request,
                previous_valid_job_id=self._last_valid_job_id,
            )
            self._jobs[job_id] = rec
            return rec

    def get_job(self, job_id: str) -> JobRecord | None:
        with self._lock:
            return self._jobs.get(job_id)

    def mark_completed(self, job_id: str, result: NestJobResponse) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            if rec.job_status == "cancelled":
                return
            rec.result = result
            rec.job_status = "completed"
            if result.status in ("completed", "partial_knapsack") and result.sheets:
                self._last_valid_job_id = job_id

    def mark_failed(self, job_id: str, error: str) -> None:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return
            if rec.job_status != "cancelled":
                rec.job_status = "failed"
                rec.error = error

    def cancel_job(self, job_id: str) -> tuple[JobRecord | None, str | None]:
        with self._lock:
            rec = self._jobs.get(job_id)
            if rec is None:
                return None, self._last_valid_job_id
            rec.cancel_event.set()
            if rec.job_status == "running":
                rec.job_status = "cancelled"
            return rec, rec.previous_valid_job_id or self._last_valid_job_id

    def get_last_valid_job_id(self) -> str | None:
        with self._lock:
            return self._last_valid_job_id

    def job_export_dir(self, job_id: str) -> Path:
        d = self.export_root / job_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def cleanup(self) -> None:
        shutil.rmtree(self.export_root, ignore_errors=True)
