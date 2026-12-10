import argparse
import logging
import os
import subprocess
import sys
import time

import pandas as pd

from .data import DIRECTORY, TZ, refresh_count
from .predict import run


def start_update() -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-u", "-m", "station_5052.update_worker", "--반복"],
        cwd=DIRECTORY.parent,
        env=os.environ | {"PYTHONIOENCODING": "utf-8"},
    )


def update_once():
    origin = refresh_count()
    result = run(origin)
    print(f"5052 예측 갱신 {origin:%Y-%m-%d %H:%M} ({len(result)}시간)", flush=True)


def main():
    parser = argparse.ArgumentParser(description="5052 수량 및 예측 갱신")
    parser.add_argument("--반복", action="store_true")
    args = parser.parse_args()
    if not args.반복:
        update_once()
        return
    while True:
        try:
            update_once()
        except Exception:
            logging.exception("5052 갱신 실패")
        now = pd.Timestamp.now(tz=TZ)
        next_update = now.floor("h") + pd.Timedelta(hours=1, minutes=10)
        time.sleep(max(60, (next_update - now).total_seconds()))
