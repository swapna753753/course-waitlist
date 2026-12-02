"""Minimal command-line driver for one course offering.

Usage:
    python -m waitlist.cli --capacity 2 --prereq CS101

Commands (one per line, from stdin or interactive):
    learner <id> [completed_course ...]   register a learner and their completed courses
    enroll <id>
    drop <id>
    status
    quit
"""

from __future__ import annotations

import argparse
import io
import sys
from typing import Iterable

from .enrollment import CourseOffering, LearnerRegistry


def main(argv: list[str] | None = None, stdin: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Course waitlist prototype")
    parser.add_argument("--course", default="CS201")
    parser.add_argument("--capacity", type=int, default=2)
    parser.add_argument("--prereq", action="append", default=[], help="repeatable")
    args = parser.parse_args(argv)

    registry = LearnerRegistry()
    try:
        course = CourseOffering(args.course, args.capacity, registry, args.prereq)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    print(f"{course.course_id}: capacity={course.capacity} prerequisites={sorted(course.prerequisites)}")
    # Read raw bytes as UTF-8 and drop a leading byte-order mark: Windows PowerShell
    # pipes add one, and the console's default code page would otherwise mangle it.
    stream = stdin if stdin is not None else io.TextIOWrapper(
        sys.stdin.buffer, encoding="utf-8-sig", errors="replace"
    )
    for line in stream:
        parts = line.lstrip("﻿").split()
        if not parts:
            continue
        cmd, rest = parts[0].lower(), parts[1:]
        if cmd == "quit":
            break
        if cmd == "learner" and rest:
            registry.add(rest[0], rest[1:])
            print(f"learner {rest[0]} completed={sorted(rest[1:])}")
        elif cmd in ("enroll", "drop") and len(rest) == 1:
            r = getattr(course, cmd)(rest[0])
            extra = ""
            if r.promoted:
                extra += f" promoted={r.promoted}"
            if r.skipped:
                extra += f" skipped={','.join(r.skipped)}"
            print(f"{r.status.value}: {r.message}{extra}")
        elif cmd == "status":
            s = course.snapshot()
            print(f"enrolled={list(s.enrolled)} waitlist={list(s.waitlist)} seats_available={s.seats_available}")
        else:
            print(f"unrecognised command: {line.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
