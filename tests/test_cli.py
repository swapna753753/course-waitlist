import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = (ROOT / "examples" / "demo.txt").read_text(encoding="utf-8")


def run_cli(stdin_bytes: bytes) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    proc = subprocess.run(
        [sys.executable, "-m", "waitlist.cli", "--capacity", "2", "--prereq", "CS101"],
        input=stdin_bytes, capture_output=True, cwd=ROOT, env=env, check=True,
    )
    return proc.stdout.decode("utf-8", errors="replace")


def test_cli_demo_runs_end_to_end():
    out = run_cli(DEMO.encode("utf-8"))
    assert "unrecognised" not in out
    assert "DROPPED: Dropped. Promoted L3 from waitlist." in out
    assert "enrolled=['L2', 'L3'] waitlist=['L4']" in out


def test_cli_accepts_input_with_byte_order_mark():
    # Windows PowerShell prepends a UTF-8 BOM when piping text to a program.
    out = run_cli(b"\xef\xbb\xbf" + DEMO.encode("utf-8"))
    assert "unrecognised" not in out
    assert "learner L1 completed=['CS101']" in out
    assert "promoted=L3" in out
