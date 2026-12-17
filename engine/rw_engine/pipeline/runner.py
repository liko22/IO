"""The job runner (TODO.md E6.3): one worker thread, a FIFO queue, progress persisted and pushed.

- `start()` first recovers from the previous run:
  - jobs left RUNNING become FAILED `JOB_INTERRUPTED`;
  - QUEUED jobs are queued again in id order;
  - files in the outputs folder that belong to no finished job are deleted.
- Each job: QUEUED → RUNNING → DONE | FAILED | CANCELLED. The output is written to
  `<data_dir>/outputs/job-<id>.<ext>`; a failed or cancelled job's output is deleted.
- **Cancelling:** `request_cancel(id)` sets a flag the job checks at every progress report. A job
  cancelled while still QUEUED is skipped when dequeued (`cancel_job` already marked it).
- **Stopping the engine:** `stop()` interrupts the running job, which becomes FAILED
  `JOB_INTERRUPTED`, like a crash would.
- Progress is written to the job row and published on the EventHub at most every
  `progress_interval_ms`, and at every stage change.
- Only ids, stages, counts and error codes are logged.
"""

from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from rw_engine.clock import Clock
from rw_engine.config import Settings
from rw_engine.enums import JobStage, JobStatus
from rw_engine.errors import EngineError, ErrorCode, JobCancelled
from rw_engine.pipeline.events import EventHub, JobEvent
from rw_engine.pipeline.faces import FACE_MASKED_MS, FACE_TRACKS, FULLY_MASKED_FRAMES, MASKED_TRACKS
from rw_engine.pipeline.jobs import JobSettings, load_summary
from rw_engine.pipeline.progress import Throttle, overall
from rw_engine.pipeline.stages import (
    AUDIO_SAMPLES,
    FAIL_CLOSED_AUDIO_SEGMENTS,
    FAIL_CLOSED_VIDEO_FRAMES,
    FRAMES,
    Pipeline,
    StageContext,
    run_pipeline,
)
from rw_engine.storage.db import BEGIN_OPTION
from rw_engine.storage.models import Job

log = logging.getLogger(__name__)

_STOP = -1  # queue sentinel


def _write(engine: Engine) -> Session:
    return Session(bind=engine.connect().execution_options(**{BEGIN_OPTION: "IMMEDIATE"}))


def _stats_json(ctx: StageContext) -> str:
    return json.dumps(
        {
            "frames": ctx.stats[FRAMES],
            "audio_samples": ctx.stats[AUDIO_SAMPLES],
            "fail_closed": {
                "video_frames": ctx.stats[FAIL_CLOSED_VIDEO_FRAMES],
                "audio_segments": ctx.stats[FAIL_CLOSED_AUDIO_SEGMENTS],
            },
            "audio": {
                "segments": ctx.stats["beep_segments"],
                "beep_ms": ctx.stats["beep_ms"],
                "fail_closed_audio": bool(ctx.stats["fail_closed_audio"]),
                "words": {
                    k.removeprefix("words_"): v for k, v in ctx.stats.items() if k.startswith("words_")
                },
            },
            "faces": {
                "tracks": ctx.stats[FACE_TRACKS],
                "reporter_tracks_unmasked": ctx.stats["reporter_tracks_unmasked"],
                "reporter_scores": ctx.reporter_scores,
                "masked_tracks": ctx.stats[MASKED_TRACKS],
                "masked_ms": ctx.stats[FACE_MASKED_MS],
                "fully_masked_frames": ctx.stats[FULLY_MASKED_FRAMES],
            },
            "warnings": [w.code.value for w in ctx.warnings],
        },
        sort_keys=True,
    )


class JobRunner:
    def __init__(
        self,
        engine: Engine,
        settings: Settings,
        hub: EventHub,
        *,
        clock: Clock,
        pipeline: Pipeline | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.engine = engine
        self.outputs_dir = settings.outputs_dir
        self.hub = hub
        self.clock = clock
        self.pipeline = pipeline or Pipeline()
        self._interval_s = settings.progress_interval_ms / 1000
        self._monotonic = monotonic
        self._queue: queue.Queue[int] = queue.Queue()
        self._lock = threading.Lock()
        self._cancel: dict[int, threading.Event] = {}
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._idle = threading.Condition()
        self._unfinished = 0  # enqueued ids not yet fully handled

    # --- control (any thread) -------------------------------------------------------------------

    def start(self) -> None:
        self.recover()
        self._stopping.clear()
        self._thread = threading.Thread(target=self._work, name="rw-job-runner", daemon=True)
        self._thread.start()

    def stop(self, timeout_s: float = 30.0) -> None:
        self._stopping.set()
        with self._lock:
            for flag in self._cancel.values():
                flag.set()
        self._queue.put(_STOP)
        if self._thread is not None:
            self._thread.join(timeout_s)
            self._thread = None

    def enqueue(self, job_id: int) -> None:
        with self._idle:
            self._unfinished += 1
        self._queue.put(job_id)

    def join(self, timeout_s: float) -> bool:
        """Block until every enqueued job has been handled (tests, shutdown); False on timeout."""
        with self._idle:
            return self._idle.wait_for(lambda: self._unfinished == 0, timeout_s)

    def request_cancel(self, job_id: int) -> None:
        self._flag(job_id).set()

    def publish(self, job_id: int, *, status_change: bool = True) -> None:
        summary = load_summary(self.engine, job_id, self.clock())
        if summary is not None:
            self.hub.publish(JobEvent(job_id, summary.created_by_id, status_change, summary.to_dict()))

    def _flag(self, job_id: int) -> threading.Event:
        with self._lock:
            return self._cancel.setdefault(job_id, threading.Event())

    # --- recovery --------------------------------------------------------------------------------

    def recover(self) -> None:
        self.outputs_dir.mkdir(parents=True, exist_ok=True)
        now = self.clock()
        with _write(self.engine) as db, db.begin():
            interrupted = list(db.scalars(select(Job.id).where(Job.status == JobStatus.RUNNING)))
            if interrupted:
                db.execute(
                    update(Job)
                    .where(Job.id.in_(interrupted))
                    .values(
                        status=JobStatus.FAILED,
                        error_code=ErrorCode.JOB_INTERRUPTED.value,
                        output_path=None,
                        finished_at=now,
                        updated_at=now,
                    )
                )
            kept = {
                Path(p).name
                for p in db.scalars(select(Job.output_path).where(Job.output_path.is_not(None)))
                if p is not None
            }
            queued = list(db.scalars(select(Job.id).where(Job.status == JobStatus.QUEUED).order_by(Job.id)))
        removed = 0
        for path in self.outputs_dir.iterdir():
            if path.name not in kept and path.is_file():
                path.unlink(missing_ok=True)
                removed += 1
        for job_id in queued:
            self.enqueue(job_id)
        log.info(
            "job runner recovered",
            extra={"interrupted": len(interrupted), "requeued": len(queued), "orphans_removed": removed},
        )

    # --- the worker thread -----------------------------------------------------------------------

    def _work(self) -> None:
        while True:
            job_id = self._queue.get()
            if job_id == _STOP:
                return
            try:
                self._run(job_id)
            except Exception as exc:  # never let one job kill the worker
                log.error("job runner error", extra={"job_id": job_id, "error_type": type(exc).__name__})
            finally:
                with self._lock:
                    self._cancel.pop(job_id, None)
                with self._idle:
                    self._unfinished -= 1
                    self._idle.notify_all()

    def _claim(self, job_id: int, now: datetime) -> Job | None:
        """QUEUED → RUNNING, atomically; None if the job is gone or no longer QUEUED (cancelled)."""
        with _write(self.engine) as db, db.begin():
            claimed = db.execute(
                update(Job)
                .where(Job.id == job_id, Job.status == JobStatus.QUEUED)
                .values(
                    status=JobStatus.RUNNING,
                    stage=JobStage.PROBE,
                    progress=0.0,
                    started_at=now,
                    updated_at=now,
                )
                .returning(Job.id)
            ).first()
            if claimed is None:
                return None
            job = db.get(Job, job_id)
            if job is not None:
                db.expunge(job)
            return job

    def _update(self, job_id: int, **values: Any) -> None:
        with _write(self.engine) as db, db.begin():
            db.execute(update(Job).where(Job.id == job_id).values(updated_at=self.clock(), **values))

    def _delete_outputs(self, job_id: int) -> None:
        for path in self.outputs_dir.glob(f"job-{job_id}.*"):
            path.unlink(missing_ok=True)
        for path in self.outputs_dir.glob(f".job-{job_id}.*.part"):
            path.unlink(missing_ok=True)

    def _run(self, job_id: int) -> None:
        job = self._claim(job_id, self.clock())
        if job is None:
            return
        flag = self._flag(job_id)
        log.info("job started", extra={"job_id": job_id})
        self.publish(job_id)
        throttle = Throttle(self._interval_s, self._monotonic)
        current = [JobStage.PROBE]

        def check() -> None:
            if flag.is_set():
                raise JobCancelled

        def on_stage(stage: JobStage) -> None:
            check()
            current[0] = stage
            throttle.due(force=True)
            self._update(job_id, stage=stage, progress=overall(stage, 0.0))
            self.publish(job_id, status_change=False)
            log.info("job stage", extra={"job_id": job_id, "stage": stage.value})

        def report(fraction: float) -> None:
            check()
            if throttle.due():
                self._update(job_id, progress=overall(current[0], fraction))
                self.publish(job_id, status_change=False)

        try:
            check()
            output, ctx = run_pipeline(
                job.source_path,
                JobSettings.from_json(job.settings_json),
                self.outputs_dir / f"job-{job_id}",
                self.pipeline,
                on_stage=on_stage,
                report=report,
            )
        except JobCancelled:
            self._delete_outputs(job_id)
            if self._stopping.is_set():
                self._finish(job_id, JobStatus.FAILED, error_code=ErrorCode.JOB_INTERRUPTED.value)
            else:
                self._finish(job_id, JobStatus.CANCELLED)
        except EngineError as exc:
            self._delete_outputs(job_id)
            self._finish(job_id, JobStatus.FAILED, error_code=exc.code.value)
        except Exception as exc:
            log.error("job crashed", extra={"job_id": job_id, "error_type": type(exc).__name__})
            self._delete_outputs(job_id)
            self._finish(job_id, JobStatus.FAILED, error_code=ErrorCode.INTERNAL_ERROR.value)
        else:
            self._finish(
                job_id, JobStatus.DONE, output_path=str(output), stats_json=_stats_json(ctx), progress=1.0
            )

    def _finish(self, job_id: int, status: JobStatus, **values: Any) -> None:
        self._update(job_id, status=status, finished_at=self.clock(), **values)
        log.info(
            "job finished",
            extra={"job_id": job_id, "status": status.value, "error_code": values.get("error_code")},
        )
        self.publish(job_id)
