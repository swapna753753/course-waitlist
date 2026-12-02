import threading

import pytest

from waitlist import CourseOffering, LearnerRegistry, Status

PREREQ = "CS101"


def assert_invariants(course: CourseOffering) -> None:
    snap = course.snapshot()
    assert len(snap.enrolled) <= snap.capacity
    assert len(set(snap.enrolled)) == len(snap.enrolled), "duplicate enrollment record"
    assert len(set(snap.waitlist)) == len(snap.waitlist), "duplicate waitlist record"
    assert not set(snap.enrolled) & set(snap.waitlist), "learner both enrolled and waitlisted"
    # A waitlist only exists when the course is full.
    if snap.waitlist:
        assert len(snap.enrolled) == snap.capacity


@pytest.fixture
def registry():
    reg = LearnerRegistry()
    for i in range(1, 11):
        reg.add(f"L{i}", [PREREQ])
    reg.add("NOPRE", [])  # never satisfied the prerequisite
    return reg


def make_course(registry, capacity=2):
    return CourseOffering("CS201", capacity, registry, prerequisites=[PREREQ])


# ---------------------------------------------------------------- AC1: capacity
def test_enroll_succeeds_when_capacity_remains(registry):
    course = make_course(registry)
    r = course.enroll("L1")
    assert r.status is Status.ENROLLED and r.ok
    assert course.snapshot().enrolled == ("L1",)
    assert_invariants(course)


def test_course_without_prerequisites_accepts_anyone(registry):
    course = CourseOffering("OPEN100", 1, registry)
    assert course.enroll("NOPRE").status is Status.ENROLLED


# ------------------------------------------------------------ AC2: full / dupes
def test_full_course_puts_eligible_learner_on_waitlist(registry):
    course = make_course(registry, capacity=1)
    course.enroll("L1")
    r = course.enroll("L2")
    assert r.status is Status.WAITLISTED
    snap = course.snapshot()
    assert snap.enrolled == ("L1",) and snap.waitlist == ("L2",)
    assert_invariants(course)


def test_duplicate_enroll_of_enrolled_learner_is_rejected(registry):
    course = make_course(registry)
    course.enroll("L1")
    before = course.snapshot()
    r = course.enroll("L1")
    assert r.status is Status.ALREADY_ENROLLED and not r.ok
    assert course.snapshot() == before


def test_duplicate_enroll_of_waitlisted_learner_is_rejected(registry):
    course = make_course(registry, capacity=1)
    course.enroll("L1")
    course.enroll("L2")
    before = course.snapshot()
    r = course.enroll("L2")
    assert r.status is Status.ALREADY_WAITLISTED
    assert course.snapshot() == before
    assert_invariants(course)


# ------------------------------------------------------ AC3: drop + FIFO promote
def test_drop_promotes_earliest_waitlisted_learner_in_fifo_order(registry):
    course = make_course(registry, capacity=1)
    for lid in ("L1", "L2", "L3", "L4"):
        course.enroll(lid)
    assert course.snapshot().waitlist == ("L2", "L3", "L4")

    r = course.drop("L1")
    assert r.status is Status.DROPPED and r.promoted == "L2"
    assert course.snapshot().enrolled == ("L2",)

    r = course.drop("L2")
    assert r.promoted == "L3"
    snap = course.snapshot()
    assert snap.enrolled == ("L3",) and snap.waitlist == ("L4",)
    assert_invariants(course)


def test_drop_with_empty_waitlist_frees_a_seat(registry):
    course = make_course(registry)
    course.enroll("L1")
    r = course.drop("L1")
    assert r.status is Status.DROPPED and r.promoted is None
    assert course.snapshot().seats_available == 2


def test_waitlisted_learner_can_leave_queue_without_affecting_order(registry):
    course = make_course(registry, capacity=1)
    for lid in ("L1", "L2", "L3"):
        course.enroll(lid)
    assert course.drop("L2").status is Status.LEFT_WAITLIST
    assert course.drop("L1").promoted == "L3"
    assert_invariants(course)


def test_reenroll_after_drop_goes_to_back_of_queue(registry):
    course = make_course(registry, capacity=1)
    course.enroll("L1")
    course.enroll("L2")
    course.drop("L1")              # L2 promoted
    r = course.enroll("L1")        # course full again
    assert r.status is Status.WAITLISTED
    assert course.snapshot().waitlist == ("L1",)


# --------------------------------------------- AC4: prerequisite / skip policy
def test_ineligible_learner_is_rejected_and_not_waitlisted(registry):
    course = make_course(registry, capacity=1)
    before = course.snapshot()
    r = course.enroll("NOPRE")
    assert r.status is Status.PREREQUISITES_NOT_MET
    assert PREREQ in r.message
    assert course.snapshot() == before

    course.enroll("L1")  # now full
    r = course.enroll("NOPRE")
    assert r.status is Status.PREREQUISITES_NOT_MET
    assert course.snapshot().waitlist == ()


def test_learner_who_became_ineligible_is_skipped_and_removed(registry):
    course = make_course(registry, capacity=1)
    for lid in ("L1", "L2", "L3"):
        course.enroll(lid)
    registry.add("L2", [])  # L2's prerequisite record revoked while waiting

    r = course.drop("L1")
    assert r.promoted == "L3"
    assert r.skipped == ("L2",)
    snap = course.snapshot()
    assert snap.enrolled == ("L3",)
    assert "L2" not in snap.waitlist  # skip policy: removed, not retained
    assert_invariants(course)


def test_all_waitlisted_ineligible_leaves_seat_open(registry):
    course = make_course(registry, capacity=1)
    course.enroll("L1")
    course.enroll("L2")
    registry.add("L2", [])
    r = course.drop("L1")
    assert r.promoted is None and r.skipped == ("L2",)
    snap = course.snapshot()
    assert snap.enrolled == () and snap.waitlist == ()


# ------------------------------------------------ AC5: invalid / repeated drops
@pytest.mark.parametrize("bad_id", ["", "   ", None, 42])
def test_invalid_learner_id_is_rejected_without_state_change(registry, bad_id):
    course = make_course(registry, capacity=1)
    course.enroll("L1")
    course.enroll("L2")
    before = course.snapshot()
    assert course.enroll(bad_id).status is Status.INVALID_REQUEST
    assert course.drop(bad_id).status is Status.INVALID_REQUEST
    assert course.snapshot() == before


def test_unknown_learner_is_rejected(registry):
    course = make_course(registry)
    assert course.enroll("GHOST").status is Status.UNKNOWN_LEARNER
    assert course.drop("GHOST").status is Status.UNKNOWN_LEARNER
    assert course.snapshot().enrolled == ()


def test_drop_of_never_enrolled_learner_is_rejected(registry):
    course = make_course(registry)
    course.enroll("L1")
    before = course.snapshot()
    assert course.drop("L2").status is Status.NOT_ENROLLED
    assert course.snapshot() == before


def test_repeated_drop_does_not_promote_twice(registry):
    course = make_course(registry, capacity=1)
    for lid in ("L1", "L2", "L3"):
        course.enroll(lid)
    assert course.drop("L1").promoted == "L2"
    before = course.snapshot()
    r = course.drop("L1")
    assert r.status is Status.NOT_ENROLLED and r.promoted is None
    assert course.snapshot() == before
    assert_invariants(course)


@pytest.mark.parametrize("capacity", [0, -1, 1.5, True, "2"])
def test_invalid_capacity_is_rejected(registry, capacity):
    with pytest.raises(ValueError):
        CourseOffering("CS201", capacity, registry)


# ------------------------------------------------------------- AC6: concurrency
def _run_concurrently(fn, args):
    barrier = threading.Barrier(len(args))
    results = [None] * len(args)

    def worker(i, a):
        barrier.wait()
        results[i] = fn(a)

    threads = [threading.Thread(target=worker, args=(i, a)) for i, a in enumerate(args)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results


def test_concurrent_enrollments_never_exceed_capacity():
    reg = LearnerRegistry()
    ids = [f"C{i}" for i in range(200)]
    for lid in ids:
        reg.add(lid, [PREREQ])
    course = CourseOffering("CS201", 10, reg, prerequisites=[PREREQ])

    # every learner submits twice, simultaneously
    results = _run_concurrently(course.enroll, ids + ids)

    snap = course.snapshot()
    assert len(snap.enrolled) == 10
    assert len(snap.waitlist) == 190
    assert sorted(snap.enrolled + snap.waitlist) == sorted(ids)
    statuses = [r.status for r in results]
    assert statuses.count(Status.ENROLLED) == 10
    assert statuses.count(Status.WAITLISTED) == 190
    assert statuses.count(Status.ALREADY_ENROLLED) + statuses.count(Status.ALREADY_WAITLISTED) == 200
    assert_invariants(course)


def test_concurrent_drops_promote_each_waiting_learner_once():
    reg = LearnerRegistry()
    ids = [f"C{i}" for i in range(40)]
    for lid in ids:
        reg.add(lid, [PREREQ])
    course = CourseOffering("CS201", 20, reg, prerequisites=[PREREQ])
    for lid in ids:
        course.enroll(lid)

    enrolled = list(course.snapshot().enrolled)
    results = _run_concurrently(course.drop, enrolled + enrolled)  # each dropped twice

    promoted = [r.promoted for r in results if r.promoted]
    assert sorted(promoted) == sorted(ids[20:])     # each waiter promoted exactly once
    assert sum(r.status is Status.DROPPED for r in results) == 20
    snap = course.snapshot()
    assert sorted(snap.enrolled) == sorted(ids[20:]) and snap.waitlist == ()
    assert_invariants(course)
