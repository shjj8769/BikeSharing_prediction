# 작성일 2026 - 12 - 10
# 작성자 - Codex

"""2717 LG유플러스 마곡사옥의 운영 관측·예측 및 초기 스냅샷 GET API."""

import json
import logging
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
logger = logging.getLogger(__name__)
STATION = 2717
DATA = Path(__file__).resolve().parents[2] / "Data" / str(STATION)
ERRORS = {404: {"description": "대여소 데이터 없음"}, 500: {"description": "데이터 파일 읽기 오류"}}


def read_csv(name: str, columns: set[str]) -> pd.DataFrame:
    """UTF-8 CSV를 읽고 station_id가 일치하는 행만 반환합니다."""
    path = DATA / name
    if not path.exists():
        raise HTTPException(404, f"데이터 파일이 없습니다: {name}")
    try:
        frame = pd.read_csv(path, encoding="utf-8-sig", dtype={"station_id": str})
        if not (columns | {"station_id"}).issubset(frame.columns):
            raise ValueError("필수 컬럼 누락")
        frame = frame.loc[frame["station_id"] == str(STATION)].copy()
    except Exception:
        logger.exception("2717 데이터 읽기 실패: %s", name)
        raise HTTPException(500, f"데이터 파일을 읽지 못했습니다: {name}") from None
    if frame.empty:
        raise HTTPException(404, f"2717 기록이 없습니다: {name}")
    return frame


def read_history() -> pd.DataFrame:
    frame = read_csv("history_hourly.csv", {"target_time", "actual_inventory"})
    live_file = DATA / 'live' / 'inventory.json'
    if live_file.exists():
        try:
            records = json.loads(live_file.read_text())
            extra = pd.DataFrame([{'target_time': r['time'], 'actual_inventory': r['count']} for r in records])
            frame = pd.concat([frame, extra], ignore_index=True)
        except Exception:
            raise HTTPException(500, '운영 이력 파일을 읽지 못했습니다.') from None
    try:
        frame["time"] = pd.to_datetime(frame["target_time"], utc=True, errors="raise").dt.tz_convert("Asia/Seoul")
        if frame["time"].isna().any():
            raise ValueError("시각 누락")
        frame["actual_inventory"] = pd.to_numeric(frame["actual_inventory"], errors="raise")
    except Exception:
        logger.exception("2717 이력 형식 오류")
        raise HTTPException(500, "이력 데이터의 시각 또는 수량이 올바르지 않습니다.") from None
    return frame.drop_duplicates("time", keep="last").sort_values("time")


def nullable_number(value):
    """결측 수량을 0으로 바꾸지 않고 JSON null로 보존합니다."""
    return None if pd.isna(value) else float(value)


@router.get("/now", summary="2717 현재 대여가능수량", responses=ERRORS)
def now() -> dict:
    live_now = DATA / 'live' / 'now.json'
    if live_now.exists():
        try:
            row = json.loads(live_now.read_text())
            return {'station': STATION, 'name': '2717.LG유플러스 마곡사옥',
                    **row, 'data_mode': 'live_observation',
                    'stale': pd.Timestamp.now(tz='Asia/Seoul') - pd.Timestamp(row['time']) > pd.Timedelta(hours=2)}
        except Exception:
            raise HTTPException(500, '현재 수량 파일을 읽지 못했습니다.') from None
    station = read_csv("stations.csv", {"station_name", "latitude", "longitude"}).iloc[-1]
    history = read_history().dropna(subset=["actual_inventory"])
    if history.empty:
        raise HTTPException(404, "2717 관측 수량이 없습니다.")
    last = history.iloc[-1]
    return {
        "station": STATION, "name": station["station_name"],
        "time": last["time"].isoformat(), "count": float(last["actual_inventory"]),
        "docks": None, "lat": float(station["latitude"]), "lon": float(station["longitude"]),
        "data_mode": "historical_snapshot", "stale": True,
    }


@router.get("/history", summary="2717 최근 관측 이력", responses=ERRORS)
def history(hours: int = Query(168, ge=1, le=336, description="마지막 기록부터 몇 시간 전까지")) -> dict:
    frame = read_history()
    frame = frame.loc[frame["time"] > frame["time"].max() - pd.Timedelta(hours=hours)]
    return {
        "station": STATION, "data_mode": "mixed_history" if (DATA / "live/inventory.json").exists() else "historical_snapshot",
        "items": [{"time": row["time"].isoformat(), "count": nullable_number(row["actual_inventory"])}
                  for _, row in frame.iterrows()],
    }


@router.get("/prediction", summary="2717 최신 성공한 48시간 예측", responses=ERRORS)
def prediction() -> dict:
    live = (DATA / 'live/forecast_48h.csv').exists()
    frame = read_csv("live/forecast_48h.csv" if live else "forecast_48h.csv", {
        "forecast_origin", "target_time", "horizon_hours", "predicted_inventory",
        "predicted_rentals", "predicted_returns", "actual_inventory", "inventory_error",
        "selected_configuration", "model_version", "data_mode",
    })
    try:
        origins = pd.to_datetime(frame["forecast_origin"], utc=True, errors="raise")
        if origins.isna().any():
            raise ValueError("예측 원점 누락")
        frame = frame.loc[origins == origins.max()].copy()
        frame["_time"] = pd.to_datetime(frame["target_time"], utc=True, errors="raise").dt.tz_convert("Asia/Seoul")
        frame["horizon_hours"] = pd.to_numeric(frame["horizon_hours"], errors="raise")
        if (frame["_time"].isna().any() or len(frame) != 48
                or set(frame["horizon_hours"]) != set(range(1, 49))):
            raise ValueError("48시간 예측 구성 오류")
        base = origins.max().tz_convert("Asia/Seoul")
        if not (frame["_time"] == base + pd.to_timedelta(frame["horizon_hours"], unit="h")).all():
            raise ValueError("예측 시각 불일치")
        frame = frame.sort_values("horizon_hours")
        items = [{
            "time": row["_time"].isoformat(), "hours_ahead": int(row["horizon_hours"]),
            "day_type": "weekend" if row["_time"].dayofweek >= 5 else "weekday",
            "model": row["selected_configuration"], "model_version": row["model_version"],
            "count": nullable_number(row["predicted_inventory"]),
            "rentals": nullable_number(row["predicted_rentals"]),
            "returns": nullable_number(row["predicted_returns"]),
            "actual_count": nullable_number(row["actual_inventory"]),
            "inventory_error": nullable_number(row["inventory_error"]),
        } for _, row in frame.iterrows()]
    except Exception:
        logger.exception("2717 예측 형식 오류")
        raise HTTPException(500, "48시간 예측 데이터 형식이 올바르지 않습니다.") from None
    return {"station": STATION, "base_time": base.isoformat(),
            "data_mode": "live_inputs_forecast" if live else "historical_snapshot",
            "stale": pd.Timestamp.now(tz="Asia/Seoul") - base > pd.Timedelta(hours=2),
            "update_status": update_status(), "items": items}


@router.get("/status", summary="2717 자동 갱신 상태")
def update_status() -> dict:
    path = DATA / 'live/status.json'
    if not path.exists():
        return {'state': 'not_started', 'message': '자동 갱신 실행 전입니다.'}
    try:
        return json.loads(path.read_text())
    except Exception:
        raise HTTPException(500, '갱신 상태 파일을 읽지 못했습니다.') from None
