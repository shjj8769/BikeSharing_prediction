import logging

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from .data import NAME, PREDICTION_FILE, STATION, read_counts

router = APIRouter()
logger = logging.getLogger(__name__)


def counts():
    try:
        table = read_counts()
    except (OSError, ValueError, KeyError):
        logger.exception("5052 수량 파일 읽기 실패")
        raise HTTPException(500, "수량 파일을 읽지 못했습니다.") from None
    if table.empty:
        raise HTTPException(404, "수량 파일에 5052 기록이 없습니다.")
    return table


@router.get("/now", summary="5052 현재 대여가능수량")
def now() -> dict:
    row = counts().iloc[-1]
    return {
        "station": STATION, "name": NAME, "time": str(row["시각"]),
        "count": int(row["대여가능수량"]), "docks": int(row["거치대수"]),
        "lat": float(row["위도"]), "lon": float(row["경도"]),
    }


@router.get("/history", summary="5052 최근 대여가능수량")
def history(hours: int = Query(168, ge=1, le=336)) -> dict:
    data = counts()
    selected = data.loc[data["시각"] > data["시각"].max() - pd.Timedelta(hours=hours)]
    return {
        "station": STATION,
        "items": [
            {"time": str(time), "count": int(count)}
            for time, count in zip(selected["시각"], selected["대여가능수량"])
        ],
    }


@router.get("/prediction", summary="5052 앞으로 48시간 예측")
def prediction() -> dict:
    try:
        data = pd.read_csv(PREDICTION_FILE, encoding="utf-8-sig")
        if len(data) != 48:
            raise ValueError("예측 파일에 48개 행이 필요합니다.")
        return {
            "station": STATION,
            "base_time": str(data["기준시각"].iloc[0]),
            "items": [
                {"time": str(row["시각"]), "hours_ahead": int(row["몇시간뒤"]),
                 "day_type": row["종류"], "model": row["모델"], "count": int(row["예측대수"])}
                for _, row in data.iterrows()
            ],
        }
    except FileNotFoundError:
        raise HTTPException(404, "5052 예측 파일이 없습니다.") from None
    except (OSError, ValueError, KeyError):
        logger.exception("5052 예측 파일 읽기 실패")
        raise HTTPException(500, "예측 파일을 읽지 못했습니다.") from None
