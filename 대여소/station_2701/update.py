"""Start the 2701 collection and prediction worker as a child process."""

# 작업일 2026-12-10 · 작업자 최현준
import os
from pathlib import Path
import subprocess
import sys

UPDATE_SCRIPT = Path(__file__).resolve().parent / "Note" / "갱신.py"


def start_update() -> subprocess.Popen:
    """Start one worker. The server owns its shutdown."""
    return subprocess.Popen(
        [sys.executable, "-u", str(UPDATE_SCRIPT), "--repeat"],
        env=os.environ | {"PYTHONIOENCODING": "utf-8"},
    )


if __name__ == "__main__":
    os.execv(sys.executable, [sys.executable, str(UPDATE_SCRIPT), *sys.argv[1:]])
