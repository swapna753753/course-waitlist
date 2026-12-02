# Course Enrollment & FIFO Waitlist

[![tests](https://github.com/swapna753753/course-waitlist/actions/workflows/tests.yml/badge.svg)](https://github.com/swapna753753/course-waitlist/actions/workflows/tests.yml)

A small, well-tested service for **one course offering** that handles enroll, drop, and first-in-first-out
waitlist promotion with a prerequisite check. Built as an AI-assisted engineering exercise.

No starter project was supplied, so this uses the brief's fallback: an in-memory Python service plus a minimal CLI.

| Document | What it covers |
|---|---|
| [DESIGN.md](DESIGN.md) | Service boundary, data and API, invariants, promotion rule, concurrency, tradeoffs |
| [AI_USAGE.md](AI_USAGE.md) | Prompts, AI responses, what was accepted, edited or rejected, and verification evidence |

## Key assumptions (summary)
- **Prerequisite:** a learner must have completed **every** prerequisite course.
- An ineligible learner is **rejected at request time** and never joins the waitlist.
- Eligibility is **checked again at promotion time**. If the learner at the front of the queue is no longer eligible,
  they are **skipped and removed** from the waitlist (reported in `Result.skipped`), and the next learner is considered.
- Duplicate enroll requests and duplicate or invalid drops return a clear status and **never change state**.
- `drop` also lets a waitlisted learner leave the queue.

## Project layout
```
waitlist/enrollment.py   CourseOffering, LearnerRegistry, Result, Status
waitlist/cli.py          minimal command-line driver
tests/test_enrollment.py 26 service tests
tests/test_cli.py        2 end-to-end CLI tests
examples/demo.txt        sample CLI session
```

## Setup and run the tests
Requires Python 3.10 or newer. The only dependency is pytest.

**macOS / Linux**
```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -v
```

**Windows (PowerShell or Command Prompt)**
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -v
```
These commands call the virtual environment's Python directly, so no activation step is needed (PowerShell's execution policy often blocks `Activate.ps1`).

GitHub Actions runs the same suite and the CLI demo on Linux, Windows and macOS with Python 3.10–3.13 on every push (see the badge above).
Output:
```
collected 28 items
tests/test_cli.py::test_cli_demo_runs_end_to_end PASSED
tests/test_cli.py::test_cli_accepts_input_with_byte_order_mark PASSED
tests/test_enrollment.py::test_enroll_succeeds_when_capacity_remains PASSED
tests/test_enrollment.py::test_full_course_puts_eligible_learner_on_waitlist PASSED
tests/test_enrollment.py::test_duplicate_enroll_of_enrolled_learner_is_rejected PASSED
tests/test_enrollment.py::test_drop_promotes_earliest_waitlisted_learner_in_fifo_order PASSED
tests/test_enrollment.py::test_learner_who_became_ineligible_is_skipped_and_removed PASSED
tests/test_enrollment.py::test_repeated_drop_does_not_promote_twice PASSED
tests/test_enrollment.py::test_concurrent_enrollments_never_exceed_capacity PASSED
...
============================= 28 passed in 0.44s ==============================
```

### Test coverage by acceptance criterion
| Criterion | Tests |
|---|---|
| AC1 capacity available | `test_enroll_succeeds_when_capacity_remains`, `test_course_without_prerequisites_accepts_anyone` |
| AC2 full, duplicates | `test_full_course_puts_eligible_learner_on_waitlist`, `test_duplicate_enroll_of_*` |
| AC3 FIFO promotion | `test_drop_promotes_earliest_waitlisted_learner_in_fifo_order`, `test_waitlisted_learner_can_leave_queue_*`, `test_reenroll_after_drop_*` |
| AC4 prerequisite, skip policy | `test_ineligible_learner_is_rejected_and_not_waitlisted`, `test_learner_who_became_ineligible_is_skipped_and_removed`, `test_all_waitlisted_ineligible_leaves_seat_open` |
| AC5 invalid, repeated | `test_invalid_learner_id_*`, `test_unknown_learner_is_rejected`, `test_drop_of_never_enrolled_*`, `test_repeated_drop_*`, `test_invalid_capacity_*` |
| AC6 concurrency | `test_concurrent_enrollments_never_exceed_capacity`, `test_concurrent_drops_promote_each_waiting_learner_once` |
| CLI end-to-end | `test_cli_demo_runs_end_to_end`, `test_cli_accepts_input_with_byte_order_mark` |

## Demo (CLI)
```bash
# macOS/Linux
.venv/bin/python -m waitlist.cli --capacity 2 --prereq CS101 < examples/demo.txt
# Windows PowerShell
Get-Content examples\demo.txt | .venv\Scripts\python -m waitlist.cli --capacity 2 --prereq CS101
# Windows Command Prompt
.venv\Scripts\python -m waitlist.cli --capacity 2 --prereq CS101 < examples\demo.txt
```
```
ENROLLED: Enrolled.
ENROLLED: Enrolled.
PREREQUISITES_NOT_MET: Missing prerequisites: CS101.
WAITLISTED: Course full; waitlist position 1.
WAITLISTED: Course full; waitlist position 2.
ALREADY_WAITLISTED: Learner is already on the waitlist.
enrolled=['L1', 'L2'] waitlist=['L3', 'L4'] seats_available=0
DROPPED: Dropped. Promoted L3 from waitlist. promoted=L3
enrolled=['L2', 'L3'] waitlist=['L4'] seats_available=0
NOT_ENROLLED: Learner is not enrolled or waitlisted.
UNKNOWN_LEARNER: No such learner.
```

## Limitations and follow-up risks
- **In-memory only.** State is lost when the process exits. Durable storage would need the same atomic unit
  implemented as a database transaction with a row lock or optimistic versioning (see DESIGN.md §6).
- **Single-process locking.** `threading.Lock` doesn't protect several service instances. A distributed
  deployment needs database-level or distributed locking.
- **The concurrency test is probabilistic.** It passes reliably with the lock. A separate mutation run
  (AI_USAGE.md §4) showed corruption in 22 of 30 runs without the lock. Even so, a passing run can't *prove* the absence of races.
- **Skipped learners are not notified.** They show up only in `Result.skipped`. A real system would notify
  them and keep an audit trail.
- **Eligibility is checked at request and promotion time only.** If an enrolled learner's record changes after enrollment, they are not removed.
- **No waitlist cap or expiry,** and no "offer and accept within N hours" step. Promotion enrolls the learner immediately.
- **The registry is a stub** for the real student-records system. A slow lookup would be made while holding the offering lock.
