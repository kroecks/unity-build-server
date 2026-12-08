"""Background jobs: slow housekeeping (deleting builds, trimming history,
cleaning disk, removing a project's clone) that shouldn't hang on the request
that asked for it.

The request starts a job and answers straight away with its id; the work runs
as an asyncio task on the server (file deletion in a worker thread, so the
event loop keeps serving pages and log streams meanwhile). Closing the page
doesn't stop it, and any page can see it: GET /api/jobs lists running jobs and
the last few finished ones with their outcome.

Jobs live in memory only. A restart drops the list (and stops a job part way;
re-running it picks up what's left, since every job here is "delete what's
still there").
"""

from __future__ import annotations

import asyncio
import time
import traceback
import uuid
from typing import Any, Awaitable, Callable, Optional

KEEP_FINISHED = 20           # finished jobs remembered for the page
KEEP_FINISHED_S = 6 * 3600   # …and for at most this long


class Job:
    def __init__(self, kind: str, title: str):
        self.id = uuid.uuid4().hex[:12]
        self.kind = kind
        self.title = title
        self.state = "running"          # running | success | failed
        self.done = 0
        self.total = 0
        self.message = ""               # what it's doing now / how it ended
        self.result: Any = None         # the endpoint's usual answer, when finished
        self.error = ""
        self.created_at = time.time()
        self.finished_at: Optional[float] = None
        self.task: Optional[asyncio.Task] = None

    def progress(self, done: Optional[int] = None, total: Optional[int] = None, message: Optional[str] = None) -> None:
        """Called from the job (event loop or worker thread: plain attribute
        writes, read by the next poll)."""
        if total is not None:
            self.total = total
        if done is not None:
            self.done = done
        if message is not None:
            self.message = message

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "state": self.state,
                "done": self.done, "total": self.total, "message": self.message,
                "result": self.result, "error": self.error, "created_at": self.created_at,
                "finished_at": self.finished_at,
                "elapsed": round((self.finished_at or time.time()) - self.created_at, 1)}


class Jobs:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}

    def start(self, kind: str, title: str, work: Callable[[Job], Awaitable[Any]],
              on_done: Optional[Callable[[Job], None]] = None) -> Job:
        """Run work(job) in the background; its return value becomes job.result."""
        job = Job(kind, title)
        self._jobs[job.id] = job
        self._prune()

        async def run() -> None:
            try:
                job.result = await work(job)
                job.state = "success"
            except asyncio.CancelledError:
                job.state, job.error = "failed", "stopped (server shutting down)"
                raise
            except Exception as e:      # noqa: BLE001 - shown to the user
                job.state, job.error = "failed", str(e) or e.__class__.__name__
                print(f"[jobs] {job.kind} {job.id} failed:\n{traceback.format_exc()}", flush=True)
            finally:
                job.finished_at = time.time()
                if on_done:
                    try:
                        on_done(job)
                    except Exception:   # noqa: BLE001
                        traceback.print_exc()

        job.task = asyncio.get_running_loop().create_task(run())
        return job

    def running(self, kind: str) -> Optional[Job]:
        return next((j for j in self._jobs.values() if j.kind == kind and j.state == "running"), None)

    def get(self, job_id: str) -> Optional[Job]:
        return self._jobs.get(job_id)

    def list(self) -> list[dict]:
        self._prune()
        return [j.public() for j in sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)]

    def _prune(self) -> None:
        now = time.time()
        done = sorted((j for j in self._jobs.values() if j.state != "running"),
                      key=lambda j: j.finished_at or 0, reverse=True)
        for i, j in enumerate(done):
            if i >= KEEP_FINISHED or now - (j.finished_at or now) > KEEP_FINISHED_S:
                self._jobs.pop(j.id, None)
