# 작성일 2026 - 12 - 10
# 작성자 - 신현진
# (2728 코드를 복사해 2733 마곡13단지 정문 앞용으로 바꿈)

"""2733 마곡13단지 정문 앞의 수량·예측을 조회하는 읽기 전용(GET) API.

- 실시간 수량 : project/Data/2733/7stations_recent7days.csv, 7stations_recent7days_2.csv, 7stations_realtime.csv (매시간 갱신)
- 48시간 예측 : project/Data/2733/2733_2026_48시간예측.csv  (Note/예측_만들기.py 로 만듦, 약 3분 20초)
예측 계산은 오래 걸려서 API 요청 때 하지 않고, 미리 만든 파일만 읽습니다.
"""

import logging
from pathlib import Path

import pandas as pd
from fastapi import APIRouter, HTTPException, Query

router = APIRouter()
logger = logging.getLogger(__name__)

STATION = 2733
DATA = Path(__file__).resolve().parents[2] / "Data" / "2733"       # project/Data/2733
COUNT_FILES = [DATA / "7stations_recent7days.csv", DATA / "7stations_recent7days_2.csv",
               DATA / "7stations_realtime.csv"]                  # 수정일 2026 - 12 - 09 / 수정자 - 신현진 (실시간 수량 파일 추가, Note/수량_API.py)
PREDICTION_FILE = DATA / "2733_2026_48시간예측.csv"
ERRORS = {500: {"description": "데이터 파일 읽기 오류"}}


def read_counts() -> pd.DataFrame:
    """실시간 수량 파일에서 2733만 골라 시각 순서로 반환합니다. (같은 시각은 첫 기록만)"""

    try:
        q = pd.concat([pd.read_csv(f) for f in COUNT_FILES if f.exists()])
    except Exception:
        logger.exception("2733 수량 파일 읽기 실패")
        raise HTTPException(500, "수량 파일을 읽지 못했습니다.") from None
    q = q[q["대여소번호"] == STATION].copy()
    if q.empty:
        raise HTTPException(404, "수량 파일에 2733 기록이 없습니다.")
    q["시각"] = pd.to_datetime(q["일시"].str[:19])                      # '+09:00' 제거
    return q.drop_duplicates("시각").sort_values("시각")


@router.get("/now", summary="2733 현재 대여가능수량", responses=ERRORS)
def now() -> dict:
    """수량 파일의 마지막 시각 기록을 반환합니다."""

    last = read_counts().iloc[-1]
    return {
        "station": STATION,
        "name": "마곡13단지 정문 앞",
        "time": str(last["시각"]),
        "count": int(last["대여가능수량"]),
        "docks": int(last["거치대수"]),
        "lat": float(last["위도"]),
        "lon": float(last["경도"]),
    }


@router.get("/history", summary="2733 최근 대여가능수량", responses=ERRORS)
def history(hours: int = Query(168, ge=1, le=336, description="마지막 시각부터 몇 시간 전까지")) -> dict:
    """최근 hours시간의 시간대별 수량을 오래된 순서로 반환합니다."""

    q = read_counts()
    q = q[q["시각"] > q["시각"].max() - pd.Timedelta(hours=hours)]
    return {
        "station": STATION,
        "items": [{"time": str(t), "count": int(c)} for t, c in zip(q["시각"], q["대여가능수량"])],
    }


@router.get("/prediction", summary="2733 앞으로 48시간 예측", responses=ERRORS | {404: {"description": "예측 파일 없음"}})
def prediction() -> dict:
    """Note/예측_만들기.py 가 만든 48시간 예측 파일을 반환합니다."""

    if not PREDICTION_FILE.exists():
        raise HTTPException(404, "예측 파일이 없습니다. 대여소/station_2733/Note/예측_만들기.py 를 먼저 실행하세요.")
    try:
        p = pd.read_csv(PREDICTION_FILE, encoding="utf-8-sig")
    except Exception:
        logger.exception("2733 예측 파일 읽기 실패")
        raise HTTPException(500, "예측 파일을 읽지 못했습니다.") from None
    return {
        "station": STATION,
        "base_time": str(p["기준시각"].iloc[0]),                        # 예측한 기준 시각 (이 시각의 실제 수량까지 반영)
        "items": [
            {"time": str(r["시각"]), "hours_ahead": int(r["몇시간뒤"]), "day_type": r["종류"],
             "model": r["모델"], "count": int(r["예측대수"])}
            for _, r in p.iterrows()
        ],
    }
