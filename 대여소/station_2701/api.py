"""Read-only 2701 router matching the multi-station backend contract."""

# 작업일 2026-12-10 · 작업자 최현준
from contextlib import asynccontextmanager, closing
import os
from pathlib import Path
import sqlite3
import subprocess

from fastapi import APIRouter, FastAPI, HTTPException, Query
import pandas as pd

from .update import start_update

router = APIRouter()
STATION = 2701
RUNTIME = Path(__file__).resolve().parent.parent / "Data" / "2701_hourly_runtime"
MODEL_NAME = "2701 운영 모델"


def database_path():
    return Path(os.getenv("STATION_2701_DATABASE") or RUNTIME / "observations.sqlite3").expanduser().resolve()


def read_rows(sql, params=()):
    try:
        with closing(sqlite3.connect(database_path().as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            return db.execute(sql, params).fetchall()
    except sqlite3.Error:
        raise HTTPException(503, "2701 수집 데이터에 접근할 수 없습니다.") from None


@router.get("/now")
def now():
    rows = read_rows("SELECT observed_at, stock FROM actuals ORDER BY target DESC LIMIT 1")
    if not rows:
        raise HTTPException(404, "2701 실측이 아직 없습니다.")
    observed_at, stock = rows[0]
    now_kst = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None)
    return {
        "station": STATION, "name": "마곡나루역 5번 출구 뒤편",
        "time": observed_at, "count": stock, "docks": 26,
        "lat": 37.56520081, "lon": 126.82731628,
        "stale": now_kst - pd.Timestamp(observed_at) > pd.Timedelta(hours=1),
    }


@router.get("/history")
def history(hours: int = Query(168, ge=1, le=336)):
    rows = read_rows("""
        SELECT target, stock FROM actuals
        WHERE target > datetime((SELECT MAX(target) FROM actuals), ?) ORDER BY target
    """, (f"-{hours} hours",))
    return {"station": STATION, "items": [{"time": target, "count": stock} for target, stock in rows]}


@router.get("/prediction")
def prediction():
    rows = read_rows("""
        WITH latest AS (
            SELECT f.issue FROM forecasts AS f
            JOIN forecast_weather_sources AS s ON s.issue = f.issue AND s.provider = 'kma'
            GROUP BY f.issue HAVING COUNT(*) = 48 AND MIN(f.lead) = 1 AND MAX(f.lead) = 48
            ORDER BY f.issue DESC LIMIT 1
        )
        SELECT f.issue, f.target, f.lead, f.estimate, s.forecast_base
        FROM latest JOIN forecasts AS f USING (issue)
        JOIN forecast_weather_sources AS s USING (issue)
        ORDER BY f.lead
    """)
    if not rows:
        raise HTTPException(404, "2701의 48시간 예측이 아직 없습니다.")
    issue, _, _, _, forecast_base = rows[0]
    now_kst = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None)
    return {
        "station": STATION, "base_time": issue, "forecast_base": forecast_base,
        "stale": now_kst.floor("h") > pd.Timestamp(issue),
        "items": [
            {"time": target, "hours_ahead": lead, "count": estimate,
             "day_type": "주말" if pd.Timestamp(target).dayofweek >= 5 else "평일",
             "model": MODEL_NAME}
            for _, target, lead, estimate, _ in rows
        ],
    }


# Standalone ASGI entry point. The shared backend can mount router by itself.
@asynccontextmanager
async def lifespan(_app):
    worker = start_update() if os.getenv("AUTO_UPDATE") == "1" else None
    try:
        yield
    finally:
        if worker is not None and worker.poll() is None:
            worker.terminate()
            try:
                worker.wait(timeout=5)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait()


app = FastAPI(title="2701 따릉이 재고 예측", lifespan=lifespan)
app.include_router(router, prefix="/2701")
