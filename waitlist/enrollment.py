"""Enrollment, drop, and FIFO waitlist promotion for a single course offering.

Policies (see DESIGN.md for rationale):
  * Prerequisite rule: a learner is eligible when their completed courses
    include every prerequisite of the offering.
  * Eligibility is checked when a learner asks to enroll (ineligible learners are
    rejected and never join the waitlist) AND again at promotion time.
  * Skip policy: if the learner at the head of the waitlist is no longer eligible
    when a seat opens, they are REMOVED from the waitlist (reported in
    Result.skipped) and the next learner is considered. They do not keep their place.
  * All public operations are atomic with respect to each other (one lock per
    offering). Invalid or duplicate requests never change state.
"""

from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable


class Status(str, Enum):
    ENROLLED = "ENROLLED"
    WAITLISTED = "WAITLISTED"
    ALREADY_ENROLLED = "ALREADY_ENROLLED"
    ALREADY_WAITLISTED = "ALREADY_WAITLISTED"
    PREREQUISITES_NOT_MET = "PREREQUISITES_NOT_MET"
    UNKNOWN_LEARNER = "UNKNOWN_LEARNER"
    INVALID_REQUEST = "INVALID_REQUEST"
    DROPPED = "DROPPED"
    LEFT_WAITLIST = "LEFT_WAITLIST"
    NOT_ENROLLED = "NOT_ENROLLED"


SUCCESS_STATUSES = frozenset(
    {Status.ENROLLED, Status.WAITLISTED, Status.DROPPED, Status.LEFT_WAITLIST}
)


@dataclass(frozen=True)
class Result:
    status: Status
    learner_id: str | None
    message: str
    promoted: str | None = None          # learner moved from waitlist to enrolled
    skipped: tuple[str, ...] = ()        # ineligible learners removed during promotion

    @property
    def ok(self) -> bool:
        return self.status in SUCCESS_STATUSES


class LearnerRegistry:
    """In-memory record of learners and the courses they have completed.

    Stands in for the student-records system. It is mutable so that a learner's
    record can change while they wait (e.g. a prerequisite grade is revoked).
    """

    def __init__(self) -> None:
        self._completed: dict[str, frozenset[str]] = {}
        self._lock = threading.Lock()

    def add(self, learner_id: str, completed_courses: Iterable[str] = ()) -> None:
        with self._lock:
            self._completed[learner_id] = frozenset(completed_courses)

    def exists(self, learner_id: str) -> bool:
        with self._lock:
            return learner_id in self._completed

    def completed_courses(self, learner_id: str) -> frozenset[str]:
        with self._lock:
            return self._completed.get(learner_id, frozenset())


@dataclass(frozen=True)
class Snapshot:
    capacity: int
    enrolled: tuple[str, ...]
    waitlist: tuple[str, ...]

    @property
    def seats_available(self) -> int:
        return self.capacity - len(self.enrolled)


class CourseOffering:
    def __init__(
        self,
        course_id: str,
        capacity: int,
        registry: LearnerRegistry,
        prerequisites: Iterable[str] = (),
    ) -> None:
        if not isinstance(course_id, str) or not course_id.strip():
            raise ValueError("course_id must be a non-empty string")
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.course_id = course_id
        self.capacity = capacity
        self.prerequisites = frozenset(prerequisites)
        self._registry = registry
        # dict keeps insertion order (enrollment order) and gives O(1) membership.
        self._enrolled: dict[str, None] = {}
        self._waitlist: deque[str] = deque()
        self._waitlisted: set[str] = set()  # O(1) membership mirror of _waitlist
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ queries
    def snapshot(self) -> Snapshot:
        with self._lock:
            return Snapshot(self.capacity, tuple(self._enrolled), tuple(self._waitlist))

    def is_eligible(self, learner_id: str) -> bool:
        return self.prerequisites <= self._registry.completed_courses(learner_id)

    # --------------------------------------------------------------- commands
    def enroll(self, learner_id: str) -> Result:
        invalid = self._validate(learner_id)
        if invalid:
            return invalid
        with self._lock:
            if learner_id in self._enrolled:
                return Result(Status.ALREADY_ENROLLED, learner_id, "Learner is already enrolled.")
            if learner_id in self._waitlisted:
                return Result(Status.ALREADY_WAITLISTED, learner_id, "Learner is already on the waitlist.")
            if not self.is_eligible(learner_id):
                missing = sorted(self.prerequisites - self._registry.completed_courses(learner_id))
                return Result(
                    Status.PREREQUISITES_NOT_MET,
                    learner_id,
                    f"Missing prerequisites: {', '.join(missing)}.",
                )
            if len(self._enrolled) < self.capacity:
                self._enrolled[learner_id] = None
                return Result(Status.ENROLLED, learner_id, "Enrolled.")
            self._waitlist.append(learner_id)
            self._waitlisted.add(learner_id)
            return Result(
                Status.WAITLISTED,
                learner_id,
                f"Course full; waitlist position {len(self._waitlist)}.",
            )

    def drop(self, learner_id: str) -> Result:
        """Drop an enrolled learner (promoting from the waitlist) or remove a
        waitlisted learner from the queue."""
        invalid = self._validate(learner_id)
        if invalid:
            return invalid
        with self._lock:
            if learner_id in self._enrolled:
                del self._enrolled[learner_id]
                promoted, skipped = self._promote()
                msg = "Dropped."
                if promoted:
                    msg += f" Promoted {promoted} from waitlist."
                return Result(Status.DROPPED, learner_id, msg, promoted, skipped)
            if learner_id in self._waitlisted:
                self._waitlist.remove(learner_id)
                self._waitlisted.discard(learner_id)
                return Result(Status.LEFT_WAITLIST, learner_id, "Removed from waitlist.")
            return Result(Status.NOT_ENROLLED, learner_id, "Learner is not enrolled or waitlisted.")

    # ---------------------------------------------------------------- helpers
    def _validate(self, learner_id: object) -> Result | None:
        if not isinstance(learner_id, str) or not learner_id.strip():
            return Result(Status.INVALID_REQUEST, None, "learner_id must be a non-empty string.")
        if not self._registry.exists(learner_id):
            return Result(Status.UNKNOWN_LEARNER, learner_id, "No such learner.")
        return None

    def _promote(self) -> tuple[str | None, tuple[str, ...]]:
        """Fill open seats from the head of the waitlist. Caller holds the lock.

        Ineligible learners at the head are removed (skip policy) so they
        cannot block the queue.
        """
        promoted: str | None = None
        skipped: list[str] = []
        while len(self._enrolled) < self.capacity and self._waitlist:
            candidate = self._waitlist.popleft()
            self._waitlisted.discard(candidate)
            if self.is_eligible(candidate):
                self._enrolled[candidate] = None
                promoted = candidate
            else:
                skipped.append(candidate)
        return promoted, tuple(skipped)
