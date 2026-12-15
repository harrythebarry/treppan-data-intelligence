"""Per-person limits on forwarded calls: a rate, calls running at once, and jobs running at once.

Held in memory, so they apply per Brain process. That is enough to stop one person (or one runaway tab) from
filling the engine; the engine keeps its own limits for the whole group.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class Refusal:
    reason: str
    retry_after: int


class Ticket:
    """One admitted call. `release()` is safe to call more than once."""

    def __init__(self, limiter: PersonLimiter, person: str, job: bool) -> None:
        self._limiter = limiter
        self._person = person
        self._job = job
        self._released = False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._limiter._release(self._person, self._job)


class PersonLimiter:
    def __init__(self, *, per_minute: int, max_in_flight: int, max_jobs: int,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self.max_in_flight = max_in_flight
        self.max_jobs = max_jobs
        self._clock = clock
        self._lock = threading.Lock()
        self._recent: dict[str, deque[float]] = defaultdict(deque)
        self._in_flight: dict[str, int] = defaultdict(int)
        self._jobs: dict[str, int] = defaultdict(int)

    def acquire(self, person: str, *, job: bool = False) -> Ticket | Refusal:
        with self._lock:
            now = self._clock()
            recent = self._recent[person]
            while recent and now - recent[0] >= 60.0:
                recent.popleft()
            if len(recent) >= self.per_minute:
                return Refusal("rate", max(1, int(60.0 - (now - recent[0])) + 1))
            if self._in_flight[person] >= self.max_in_flight:
                return Refusal("in_flight", 2)
            if job and self._jobs[person] >= self.max_jobs:
                return Refusal("jobs", 5)
            recent.append(now)
            self._in_flight[person] += 1
            if job:
                self._jobs[person] += 1
            return Ticket(self, person, job)

    def _release(self, person: str, job: bool) -> None:
        with self._lock:
            self._in_flight[person] = max(0, self._in_flight[person] - 1)
            if job:
                self._jobs[person] = max(0, self._jobs[person] - 1)

    def running(self, person: str) -> tuple[int, int]:
        """Calls and jobs this person has running now (for tests and diagnostics)."""
        with self._lock:
            return self._in_flight[person], self._jobs[person]
