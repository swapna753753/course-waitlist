# AI Prompt & Use Record

**Tool:** Claude Code (Anthropic, model Claude Opus 5.5), running in VS Code.
**Data shared with the AI:** the assessment brief only. No credentials, secrets or personal data. Learner IDs in code and tests are synthetic (`L1`, `C42`, `NOPRE`).

**What the AI contributed:** analysis of the brief, planning, toolchain setup, the first draft of all code,
tests and documentation, and the verification runs described in section 4.
**What the candidate did:** set the direction and scope, approved the policy decisions, reviewed the generated
work, and signed off on it (section 5).

---

## 1. Prompts and AI responses
*Prompts are paraphrased for clarity and to keep the record concise.*

| # | Activity | Prompt (paraphrased) | AI response (summary) | Decision |
|---|---|---|---|---|
| 1 | Requirement analysis | "Analyse the assessment brief and propose an implementation approach." | Mapped each acceptance criterion to a deliverable. Proposed an in-memory Python service with explicit result codes, a per-offering lock, and a documented skip policy for ineligible learners. | **Accepted** as the working plan. |
| 2 | Scope clarification | "Confirm what the brief requires to be implemented and identify any referenced resources." | Confirmed all deliverables are required within the stated scope. Found that the only linked resource (the scoring rubric) points to a local path that isn't accessible, and that no starter project was supplied. | **Accepted.** Used the brief's documented fallback (in-memory service plus CLI) and raised the missing materials with the recruiter. |
| 3 | Delivery planning | "Propose a delivery plan suitable for a public GitHub submission." | A phased plan with one commit per logical step, a `.gitignore`, and guidance to keep the assessment brief, secrets and personal data out of the repo. | **Accepted.** Excluded `*.pdf` via `.gitignore`. |
| 4 | Environment setup and implementation | "Set up the toolchain and draft the service, tests and documentation." | Installed Python and Git. Drafted `enrollment.py`, the test suite, the CLI, and the design and README documents. | **Accepted after review and edits** (sections 2 and 3). |
| 5 | Verification | "Verify that the tests detect real faults, not only that they pass." | Ran fault-injection checks: introduced deliberate bugs one at a time and confirmed the suite failed for each (section 4). | **Accepted.** Results recorded as evidence. |

## 2. Design alternatives: accepted, edited or rejected
These are options proposed or weighed during development, with the final decision and the reason for it.

| Suggestion | Decision | Reasoning |
|---|---|---|
| Return a `Result` with a status enum instead of raising exceptions for business outcomes | Accepted | Directly satisfies AC5's "clear results". Makes it easy to assert that rejected requests leave the state unchanged. |
| **Retain** an ineligible learner at the head of the queue until they become eligible | **Rejected** | That learner would block the queue, or force a re-check on every drop. Not FIFO-fair to the eligible learners behind them. |
| **Skip and remove** an ineligible learner at promotion, reported in `Result.skipped` | Accepted | Simple, deterministic and visible to the caller. Documented in DESIGN.md §5. |
| Let an ineligible learner join the waitlist and check only at promotion | **Rejected** | Gives the learner a false "waitlisted" signal. Checking at request time **and** at promotion is clearer. |
| Per-learner fine-grained locks | **Rejected** | The capacity check is a check-then-act across the whole offering. A single offering lock is the simplest correct option. |
| Treat `drop` of a waitlisted learner as `NOT_ENROLLED` | **Edited** → returns `LEFT_WAITLIST` and removes them | A learner needs a way to leave the queue, and it costs one branch. |
| `capacity` accepting `True` (since `bool` is a subclass of `int` in Python) | **Edited** to reject bools explicitly | Found during review. A parametrised test covers it. |

## 3. Issues found by verification after the first draft

| Issue | How it was found | Fix |
|---|---|---|
| The first CLI command was "unrecognised" when input was piped from PowerShell | Running the demo: `Get-Content examples\demo.txt \| python -m waitlist.cli ...` | Strip the leading UTF-8 byte-order mark (BOM) in `cli.py`. Re-ran the demo; the output is shown in the README. |
| The BOM fix only worked on a machine with UTF-8 console settings. On a default Windows setup, the BOM arrived as three garbled characters and the first CLI command was still ignored. | Final pre-submission check: fresh clone from GitHub, demo run with default encoding settings | `cli.py` now decodes stdin as UTF-8 with BOM removal (`utf-8-sig`). Added `tests/test_cli.py`, which runs the CLI as a separate process with and without a BOM. That test fails on the previous version and passes on the fix. |
| The first demo script never reached the waitlist path, because the ineligible learner was rejected before the course filled | Reading the demo output | Rewrote `examples/demo.txt` so it fills the course, then waitlists, rejects a duplicate and promotes. |

## 4. Verification evidence

**Test suite** (`python -m pytest -v`): **28 passed** (26 service tests and 2 CLI tests). The service tests cover available capacity, full capacity, duplicate
enroll (enrolled and waitlisted), FIFO promotion over multiple drops, prerequisite failure, the skip policy,
invalid IDs, unknown learners, repeated drops, invalid capacity, and two concurrency tests: 400
simultaneous enroll requests (200 learners, each submitting twice), and 40 simultaneous drops (each submitted twice).

**Fault injection.** A passing suite only shows the tests agree with the code. To show the tests would catch real
defects, each bug below was introduced, one at a time, into a throwaway copy of `enrollment.py`, and the full suite was run.
**Every injected bug was detected.**

| Deliberate bug | Suite result | Tests that caught it |
|---|---|---|
| FIFO changed to LIFO (`popleft()` → `pop()`) | 3 failed, 23 passed | `test_drop_promotes_earliest_waitlisted_learner_in_fifo_order`, `test_learner_who_became_ineligible_is_skipped_and_removed`, `test_repeated_drop_does_not_promote_twice` |
| Eligibility re-check removed at promotion | 2 failed, 24 passed | `test_learner_who_became_ineligible_is_skipped_and_removed`, `test_all_waitlisted_ineligible_leaves_seat_open` |
| Duplicate-waitlist check removed | 2 failed, 24 passed | `test_duplicate_enroll_of_waitlisted_learner_is_rejected`, `test_concurrent_enrollments_never_exceed_capacity` |
| Capacity check off by one (`<` → `<=`) | 10 failed, 16 passed | `test_full_course_puts_eligible_learner_on_waitlist`, `test_concurrent_enrollments_never_exceed_capacity`, and 8 others |
| Skipped learner kept in the queue (retain instead of remove) | 2 failed, 24 passed | `test_learner_who_became_ineligible_is_skipped_and_removed`, `test_all_waitlisted_ineligible_leaves_seat_open` |

**Lock removal.** The lock was replaced with a no-op and the check-then-act window widened with a thread yield.
Under concurrent load, **22 of 30 runs ended with a corrupted state** (over capacity or duplicate records). With the
lock in place, every run is correct. So the lock is load-bearing.

**Manual CLI run:** see README → "Demo".

## 5. Candidate review and sign-off
I have reviewed the generated code, the policy decisions and the verification evidence above, and I can explain
each branch of `enrollment.py`, the promotion and skip logic, and why the lock covers promotion.

Changes or observations from my review: Traced the skip-and-remove path and confirmed that promotion runs under the lock.

— Swapna
