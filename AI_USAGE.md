# AI Prompt & Use Record

**Tool:** Claude Code (Anthropic, model Claude Opus 5.5), running in VS Code.
**Data shared with the AI:** the assessment brief only. No credentials, secrets or personal data. Learner IDs in code and tests are synthetic (`L1`, `C42`, `NOPRE`).

**What the AI contributed:** reading and interpreting the brief, planning the work, installing tools, the first
draft of all code, tests and docs, and mutation-style verification.
**What I (the candidate) did:** set the direction and scope through the prompts below, approved the policy
decisions, and independently reviewed and verified the result (section 5).
The AI's own verification also found and fixed the issues in section 3. They are listed so the
whole process is visible.

---

## 1. Prompts and AI responses

| # | Activity | Prompt (summarised) | AI response (summary) | Decision |
|---|---|---|---|---|
| 1 | Requirement analysis | "Read the assessment PDF and suggest how to approach it." | Summarised the acceptance criteria. Proposed an in-memory Python service with result codes, a single lock and a skip-and-remove policy. Listed the tests needed for each criterion. | **Accepted** as the plan. |
| 2 | Clarifying the brief | "Do they want me to implement everything? Are there other links?" | Pulled the only hyperlink out of the PDF (the rubric `.md`). Found it points to a local file on the author's machine, so it isn't reachable. Noted that the "starter project" isn't supplied. Suggested emailing the recruiter and using the CLI fallback meanwhile. | **Accepted.** Asked the recruiter; used the fallback. |
| 3 | Delivery planning | "The final work must be in a public GitHub repo — how should we work?" | A phased plan with one commit per phase, a `.gitignore`, and advice not to commit the assessment PDF or any secrets. | **Accepted**, including `*.pdf` in `.gitignore`. |
| 4 | Implementation | "Install whatever is required and start working." | Installed Git and Python 3.12 with winget. Generated `waitlist/enrollment.py`, `tests/test_enrollment.py`, the CLI and the docs. | **Accepted with review.** See sections 2 and 3. |

## 2. Design alternatives: accepted, edited or rejected
These are options the AI proposed or weighed, with the final decision and the reason for it.

| Suggestion | Decision | Reasoning |
|---|---|---|
| Return a `Result` with a status enum instead of raising exceptions for business outcomes | Accepted | Directly satisfies AC5's "clear results". Makes it easy to assert that rejected requests leave the state unchanged. |
| **Retain** an ineligible learner at the head of the queue until they become eligible | **Rejected** | That learner would block the queue, or force a re-check on every drop. Not FIFO-fair to the eligible learners behind them. |
| **Skip and remove** an ineligible learner at promotion, reported in `Result.skipped` | Accepted | Simple, deterministic and visible to the caller. Documented in DESIGN.md §5. |
| Let an ineligible learner join the waitlist and check only at promotion | **Rejected** | Gives the learner a false "waitlisted" signal. Checking at request time **and** at promotion is clearer. |
| Per-learner fine-grained locks | **Rejected** | The capacity check is a check-then-act across the whole offering. A single offering lock is the simplest correct option. |
| Treat `drop` of a waitlisted learner as `NOT_ENROLLED` | **Edited** → returns `LEFT_WAITLIST` and removes them | A learner needs a way to leave the queue, and it costs one branch. |
| `capacity` accepting `True` (since `bool` is a subclass of `int` in Python) | **Edited** to reject bools explicitly | Caught during AI self-review. A parametrised test covers it. |

## 3. Issues found by verification after the first draft

| Issue | How it was found | Fix |
|---|---|---|
| The first CLI command was "unrecognised" when input was piped from PowerShell | Running the demo: `Get-Content examples\demo.txt \| python -m waitlist.cli ...` | Strip the leading UTF-8 BOM (`﻿`) in `cli.py`. Re-ran the demo; the output is shown in the README. |
| The first demo script never reached the waitlist path, because the ineligible learner was rejected before the course filled | Reading the demo output | Rewrote `examples/demo.txt` so it fills the course, then waitlists, rejects a duplicate and promotes. |

## 4. Verification evidence

**Test suite** (`python -m pytest -v`): **26 passed.** The tests cover available capacity, full capacity, duplicate
enroll (enrolled and waitlisted), FIFO promotion over multiple drops, prerequisite failure, the skip policy,
invalid IDs, unknown learners, repeated drops, invalid capacity, and two concurrency tests: 400
simultaneous enroll requests (200 learners, each submitting twice), and 40 simultaneous drops (each submitted twice).

**Mutation check for the lock (run by the AI):** to confirm the concurrency test exercises something real, it ran a throwaway
script outside the repo. It replaces the lock with a no-op and widens the check-then-act window with a
thread yield. Result: **22 of 30 runs ended with a corrupted state** (over capacity or duplicate records).
With the lock restored, all 26 tests pass. So the lock is load-bearing, not decorative.

**Manual CLI run:** see README → "Demo".

## 5. Independent review by the candidate
Tick each item once done, and note anything you changed:
- [ ] Read `enrollment.py` line by line and can explain each branch and why the lock covers promotion.
- [ ] Hand-traced `test_learner_who_became_ineligible_is_skipped_and_removed`.
- [ ] Broke something on purpose (for example, changed `popleft()` to `pop()`) and confirmed a FIFO test fails.
- [ ] Re-ran the test suite from a fresh clone.
