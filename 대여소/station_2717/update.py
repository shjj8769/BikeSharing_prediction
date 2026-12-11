# 작성일 2026 - 12 - 10
# 작성자 - Codex
"""서버 수명과 함께 실행하는 2717 갱신 프로세스."""
import os
from pathlib import Path
import subprocess
import sys


def start_update():
    return subprocess.Popen(
        [sys.executable, '-u', '-m', 'station_2717.Note.갱신', '--반복'],
        cwd=Path(__file__).resolve().parent.parent,
        env=os.environ | {'PYTHONIOENCODING': 'utf-8'},
    )
