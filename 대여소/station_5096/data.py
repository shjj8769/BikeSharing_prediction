# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 LG사이언스파크 E14동 파일 위치와 수량 읽기. API(api.py)와 갱신(Note/)이 같이 씁니다."""

import tempfile
from pathlib import Path

import pandas as pd

STATION = 5096
NAME = "LG사이언스파크 E14동"
DIRECTORY = Path(__file__).resolve().parent                     # 대여소/station_5096
PROJECT = DIRECTORY.parents[1]                                  # BikeSharing_prediction
DATA = PROJECT / "Data" / "5096"
MODEL_FILE = DIRECTORY / "model.joblib"
PREDICTION_FILE = DATA / "5096_2026_48시간예측.csv"
COUNT_FILE = DATA / "5096_수량.csv"                              # 5096 갱신(Note/수량.py)이 매시간 모으는 수량
WEATHER_FILE = DATA / "5096_날씨.csv"                            # 마지막 예측에 쓴 날씨 (확인용)
# 수량을 읽는 파일 (뒤에 있는 파일이 같은 시각에서 우선). 2728 폴더 파일은 읽기만 함
COUNT_FILES = [
    DATA / "7일치 대여가능수량.csv",                               # 2026-11-26 21시 ~ 12-03 20시 (노트북 테스트용)
    DATA / "7stations_recent7days (3).csv",                     # 2026-12-01 21시 ~ 12-08 20시
    PROJECT / "Data" / "2728" / "7stations_recent7days.csv",
    PROJECT / "Data" / "2728" / "7stations_recent7days_2.csv",
    PROJECT / "Data" / "2728" / "7stations_realtime.csv",       # 2728 갱신이 8개 대여소를 같이 모음
    COUNT_FILE,
]


def read_counts():
    """5096 수량 기록 (시각 순, 같은 시각은 뒤 파일 우선). 칸: 시각, 대여가능수량, 거치대수, 위도, 경도 ..."""
    tables = []
    for path in COUNT_FILES:
        if path.is_file():
            t = pd.read_csv(path, encoding="utf-8-sig")
            tables.append(t[t["대여소번호"] == STATION])
    if not tables:
        return pd.DataFrame(columns=["시각", "대여가능수량", "거치대수", "위도", "경도"])
    q = pd.concat(tables, ignore_index=True)
    q["시각"] = pd.to_datetime(q["일시"].astype(str).str[:19])          # '+09:00' 제거 (한국 시각)
    return q.drop_duplicates("시각", keep="last").sort_values("시각").reset_index(drop=True)


def write_csv(table, path):
    """임시 파일에 쓰고 바꿔 끼움 (API가 쓰는 도중의 파일을 읽지 않게)"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        table.to_csv(temporary, encoding="utf-8-sig", index=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
