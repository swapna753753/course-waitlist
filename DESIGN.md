# Design: Course Enrollment & FIFO Waitlist (single offering)

## 1. Service boundary
One `CourseOffering` object owns the enrollment state of **one** course offering. It depends on a
`LearnerRegistry` (a stand-in for the student-records system) only to answer *"has learner X
completed course Y?"*. Everything else is out of scope: there is no catalog, identity, payments,
multi-term data, persistence or UI. A thin CLI (`waitlist/cli.py`) is included only to demonstrate the service.

```
CLI / tests ──► CourseOffering.enroll(id) / drop(id) / snapshot()
                      │
                      └──► LearnerRegistry.completed_courses(id)   (read-only lookup)
```

## 2. Data model
| Field | Type | Purpose |
|---|---|---|
| `capacity` | positive `int` | seat limit, fixed at construction |
| `prerequisites` | `frozenset[str]` | course IDs that must all be completed |
| `_enrolled` | `dict[str, None]` | enrolled learners (insertion-ordered, O(1) lookup) |
| `_waitlist` | `deque[str]` | FIFO queue |
| `_waitlisted` | `set[str]` | O(1) membership mirror of `_waitlist` |
| `_lock` | `threading.Lock` | serialises all mutations |

## 3. API
| Call | Possible `Result.status` |
|---|---|
| `enroll(learner_id)` | `ENROLLED`, `WAITLISTED`, `ALREADY_ENROLLED`, `ALREADY_WAITLISTED`, `PREREQUISITES_NOT_MET`, `UNKNOWN_LEARNER`, `INVALID_REQUEST` |
| `drop(learner_id)` | `DROPPED` (with `promoted` and `skipped`), `LEFT_WAITLIST`, `NOT_ENROLLED`, `UNKNOWN_LEARNER`, `INVALID_REQUEST` |
| `snapshot()` | immutable `Snapshot(capacity, enrolled, waitlist)` |

Business outcomes come back as `Result` values, not exceptions, so callers can handle them all
the same way, and a rejected request is guaranteed to have changed nothing. Only a
misconfiguration (an invalid `capacity` or `course_id` at construction) raises `ValueError`.

## 4. Invariants
These are checked after every scenario by `assert_invariants` in the tests.
1. `len(enrolled) <= capacity`
2. No learner appears twice in `enrolled` or twice in `waitlist`.
3. No learner is both enrolled and waitlisted.
4. The waitlist is non-empty only when the course is full. Promotion runs every time a seat opens.
5. Any request that is not a success leaves the state exactly as it was.

## 5. Prerequisite and waitlist policy (key assumptions)
- **Prerequisite rule:** a learner is eligible if their completed courses include **every** course in `prerequisites`.
- **At request time:** an ineligible learner gets `PREREQUISITES_NOT_MET` and does **not** join the waitlist.
- **At promotion time:** eligibility is checked again, because a record can change while the learner waits (for example, a grade is revoked).
- **Skip-and-remove policy:** when a seat opens, the head of the waitlist is popped. If that learner is still
  eligible, they are enrolled. Otherwise they are **removed from the waitlist** and reported in
  `Result.skipped`, and the next learner is considered. This repeats until the seat is filled or the queue is empty.
  *Why remove rather than retain:* a retained ineligible learner would either block the queue or be
  re-checked on every drop. Removal is simple, predictable and reported to the caller. If the learner becomes eligible again, they can re-request and join the back of the queue.
- **Drop for waitlisted learners:** `drop` also lets a waitlisted learner leave the queue (`LEFT_WAITLIST`).
  This does not change anyone else's order.
- **Re-enrolling after a drop** is a new request. If the course is full, the learner joins the back of the queue.
- **Unknown learners** (not in the registry) are rejected with `UNKNOWN_LEARNER`.

## 6. Concurrency and persistence
- State is **in memory** only, as the brief allows when no starter project is supplied.
- One `threading.Lock` per offering guards each `enroll` and `drop` as a single atomic
  check-then-act unit, including promotion. That makes it impossible for two requests to take the last seat, or for one drop to be counted twice.
- Input validation and the registry lookup for existence happen before the lock is taken. The
  eligibility check happens inside it.
- With a real database, the same unit would become a single transaction holding a row lock on the
  offering (`SELECT ... FOR UPDATE`), or use optimistic versioning.

## 7. Tradeoffs
- **One coarse lock** is simple and correct, but it serialises all requests for an offering. That's acceptable for one offering's traffic in this prototype.
- **`deque.remove`** when a waitlisted learner leaves is O(n). That's fine for realistic waitlist sizes; a linked hash map would make it O(1).
- **Promotion re-checks eligibility in the registry** while holding the offering lock. A slow external
  registry would increase contention. A real system might cache eligibility or check it asynchronously.
