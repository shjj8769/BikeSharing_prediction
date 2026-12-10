import os
import tempfile
from pathlib import Path

import pandas as pd
import requests

from station_2728.Note import 수량_API

STATION = 5052
NAME = "마곡역 7번 출구"
TZ = "Asia/Seoul"
DIRECTORY = Path(__file__).resolve().parent
PROJECT = DIRECTORY.parents[1]
MODEL_FILE = DIRECTORY / "뉴따릉이_2023학습_2026_1차잔차보정.joblib"
PREDICTION_FILE = DIRECTORY / "5052_2026_48시간예측.csv"
REALTIME_FILE = DIRECTORY / "7stations_realtime.csv"
COUNT_FILES = [
    *(PROJECT / "Data" / "2728" / name for name in (
        "7stations_recent7days.csv", "7stations_recent7days_2.csv", "7stations_realtime.csv",
    )),
    DIRECTORY / "7stations_recent7days1.csv",
    DIRECTORY / "7stations_recent7days2.csv",
    REALTIME_FILE,
]


def api_key(name):
    for folder in (DIRECTORY, DIRECTORY.parent, PROJECT):
        path = folder / ".env"
        if path.is_file():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                key, _, value = line.partition(" #")[0].partition("=")
                if key.strip() == name and value.strip():
                    return value.strip().strip("\"'")
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f".env에 {name} 설정이 필요합니다.")
    return value


def local_time(value):
    timestamp = pd.Timestamp(value)
    return timestamp if timestamp.tzinfo is None else timestamp.tz_convert(TZ).tz_localize(None)


def read_counts():
    tables = []
    for path in COUNT_FILES:
        if path.is_file():
            table = pd.read_csv(path, encoding="utf-8-sig")
            tables.append(table.loc[table["대여소번호"].eq(STATION)].copy())
    if not tables:
        return pd.DataFrame(columns=[*수량_API.열순서, "시각"])
    counts = pd.concat(tables, ignore_index=True)
    counts["시각"] = counts["일시"].map(local_time)
    return counts.drop_duplicates("시각", keep="last").sort_values("시각")


def write_csv(table, path):
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
    try:
        table.to_csv(temporary, encoding="utf-8-sig", index=False)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def refresh_count():
    key = api_key("SEOUL_API_KEY")
    now = pd.Timestamp.now(tz=TZ).floor("h")
    try:
        rows = 수량_API.받기(key, now)
        if not any(row["stationId"] == 수량_API.대여소들[STATION] for row in rows):
            rows = 수량_API.받기(key)
    except requests.RequestException as error:
        raise RuntimeError(f"서울 따릉이 API 연결 오류 ({type(error).__name__})") from None
    current = 수량_API.표로(rows, now)
    current = current.loc[current["대여소번호"].eq(STATION)]
    if current.empty:
        raise RuntimeError(f"{now:%Y-%m-%d %H:%M}의 5052 수량을 받지 못했습니다.")
    if REALTIME_FILE.exists():
        current = pd.concat([pd.read_csv(REALTIME_FILE), current], ignore_index=True)
    current["시각"] = current["일시"].map(local_time)
    current = current.drop_duplicates("시각", keep="last").sort_values("시각").drop(columns="시각")
    write_csv(current, REALTIME_FILE)
    return now.tz_localize(None)
