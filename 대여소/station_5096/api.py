# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 LG사이언스파크 E14동의 수량·예측을 조회하는 읽기 전용(GET) API. 응답 형식은 5052와 같습니다.

- 수량      : data.COUNT_FILES (2728 갱신이 모으는 8개 대여소 파일 + 5096 갱신 파일)
- 48시간 예측 : project/Data/5096/5096_2026_48시간예측.csv  (Note/예측_만들기.py 로 만듦)
예측 계산은 API 요청 때 하지 않고, 미리 만든 파일만 읽습니다.
"""

import logging
import math

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from .data import NAME, PREDICTION_FILE, STATION, read_counts

router = APIRouter()
logger = logging.getLogger(__name__)
LAT, LON = 37.56349564, 126.83583069                            # 위치 칸이 없는 옛 파일 기록용
ERRORS = {500: {"description": "데이터 파일 읽기 오류"}}


def counts() -> pd.DataFrame:
    try:
        table = read_counts()
    except (OSError, ValueError, KeyError):
        logger.exception("5096 수량 파일 읽기 실패")
        raise HTTPException(500, "수량 파일을 읽지 못했습니다.") from None
    if table.empty:
        raise HTTPException(404, "수량 파일에 5096 기록이 없습니다.")
    return table


def _값(row, name, default):
    v = row.get(name)
    return default if v is None or (isinstance(v, float) and math.isnan(v)) else v


@router.get("/now", summary="5096 현재 대여가능수량", responses=ERRORS)
def now() -> dict:
    """수량 기록의 마지막 시각 값을 반환합니다."""

    row = counts().iloc[-1]
    return {
        "station": STATION, "name": NAME, "time": str(row["시각"]),
        "count": int(row["대여가능수량"]), "docks": int(_값(row, "거치대수", 0)),
        "lat": float(_값(row, "위도", LAT)), "lon": float(_값(row, "경도", LON)),
    }


@router.get("/history", summary="5096 최근 대여가능수량", responses=ERRORS)
def history(hours: int = Query(168, ge=1, le=336, description="마지막 시각부터 몇 시간 전까지")) -> dict:
    """최근 hours시간의 시간별 수량을 오래된 순서로 반환합니다."""

    data = counts()
    selected = data.loc[data["시각"] > data["시각"].max() - pd.Timedelta(hours=hours)]
    return {
        "station": STATION,
        "items": [{"time": str(t), "count": int(c)} for t, c in zip(selected["시각"], selected["대여가능수량"])],
    }


@router.get("/prediction", summary="5096 앞으로 48시간 예측", responses=ERRORS | {404: {"description": "예측 파일 없음"}})
def prediction() -> dict:
    """Note/예측_만들기.py 가 만든 48시간 예측 파일을 반환합니다. day_type: 평일 / 주말(토·일·공휴일)"""

    try:
        data = pd.read_csv(PREDICTION_FILE, encoding="utf-8-sig")
        if len(data) != 48:
            raise ValueError("예측 파일에 48개 행이 필요합니다.")
        return {
            "station": STATION,
            "base_time": str(data["기준시각"].iloc[0]),                   # 예측 기준 시각 (이 시각의 실제 수량까지 반영)
            "items": [
                {"time": str(row["시각"]), "hours_ahead": int(row["몇시간뒤"]),
                 "day_type": row["종류"], "model": row["모델"], "count": int(row["예측대수"])}
                for _, row in data.iterrows()
            ],
        }
    except FileNotFoundError:
        raise HTTPException(404, "5096 예측 파일이 없습니다. 대여소/station_5096/Note/예측_만들기.py 를 먼저 실행하세요.") from None
    except (OSError, ValueError, KeyError):
        logger.exception("5096 예측 파일 읽기 실패")
        raise HTTPException(500, "예측 파일을 읽지 못했습니다.") from None
