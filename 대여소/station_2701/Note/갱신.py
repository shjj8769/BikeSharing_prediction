"""Refresh station stock, KMA weather and the stored 48-hour forecast."""

# 작업일 2026-12-10 · 작업자 최현준
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import logging
import os
from pathlib import Path
import sqlite3
import sys
import time

import pandas as pd

RUNTIME = Path(__file__).resolve().parents[2] / "Data" / "2701_hourly_runtime"
sys.path.insert(0, str(RUNTIME))
import collect
from replay_7days import archived_stock, seoul_key

LOGGER = logging.getLogger(__name__)


def backfill(database, hours):
    if not hours:
        return
    try:
        key = seoul_key()
    except (OSError, ValueError):
        LOGGER.info("Seoul history unavailable: configure SEOUL_BIKE_HISTORY_API_KEY.")
        return
    end = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).floor("h") - pd.Timedelta(hours=1)
    start = end - pd.Timedelta(hours=hours - 1)
    with closing(sqlite3.connect(database, timeout=30)) as db:
        collect.setup(db)
        existing = {target for target, in db.execute(
            "SELECT target FROM actuals WHERE target BETWEEN ? AND ?", (str(start), str(end))
        )}
        hours_to_fetch = [stamp for stamp in pd.date_range(start, end, freq="h") if str(stamp) not in existing]
        with ThreadPoolExecutor(max_workers=4) as pool:
            stocks = list(pool.map(lambda stamp: archived_stock(stamp, key), hours_to_fetch))
        with db:
            db.executemany("INSERT OR IGNORE INTO actuals VALUES (?, ?, ?)", [
                (str(stamp), stock, str(stamp))
                for stamp, stock in zip(hours_to_fetch, stocks) if stock is not None
            ])
        LOGGER.info("Seoul historical stock: %d/%d gaps had observations.",
                    sum(stock is not None for stock in stocks), len(hours_to_fetch))


def run_once(database, backfill_hours):
    try:
        issue = collect.refresh(database)
        LOGGER.info("Stored the 48-hour forecast for %s KST.", issue)
    finally:
        backfill(database, backfill_hours)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", "--반복", action="store_true")
    parser.add_argument("--backfill-hours", type=int, choices=range(168), default=167, metavar="0–167")
    parser.add_argument("--database", type=Path, default=os.getenv("STATION_2701_DATABASE") or RUNTIME / "observations.sqlite3")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    while True:
        try:
            run_once(args.database, args.backfill_hours)
        except Exception as error:
            # Upstream URLs may embed credentials. Log only the error type here.
            LOGGER.error("2701 update failed (%s).", type(error).__name__)
            if not args.repeat:
                return 1
        if not args.repeat:
            return 0
        now = pd.Timestamp.now(tz="Asia/Seoul")
        next_run = now.floor("h") + pd.Timedelta(minutes=10)
        if next_run <= now:
            next_run += pd.Timedelta(hours=1)
        time.sleep((next_run - now).total_seconds())


if __name__ == "__main__":
    raise SystemExit(main())
