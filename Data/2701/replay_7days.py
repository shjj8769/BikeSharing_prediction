"""Replay rolling 48-hour stock forecasts from Seoul hourly observations."""
from concurrent.futures import ThreadPoolExecutor
import os
import sqlite3
from urllib.parse import quote

import joblib
import numpy as np
import pandas as pd
import requests

import collect
import kma_weather

HISTORY_URL = "http://openapi.seoul.go.kr:8088"
STATION_ID = "ST-1718"


def seoul_key():
    key = os.getenv("SEOUL_BIKE_HISTORY_API_KEY")
    if not key:
        for line in collect.ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "SEOUL_BIKE_HISTORY_API_KEY":
                key = value.strip().strip('"\'')
                break
    if not key:
        raise ValueError("SEOUL_BIKE_HISTORY_API_KEY is missing.")
    return quote(key, safe="")


def archived_stock(stamp, key):
    # The station usually appears near row 686. Search the complete result if its position changes.
    for start, end in ((630, 750), (1, 1000), (1001, 2000), (2001, 3000), (3001, 4000)):
        url = f"{HISTORY_URL}/{key}/json/bikeListHist/{start}/{end}/{stamp:%Y%m%d%H}"
        for attempt in range(2):
            try:
                response = requests.get(url, timeout=10, allow_redirects=False)
                response.raise_for_status()
                data = response.json().get("getStationListHist", {})
                break
            except (requests.RequestException, ValueError):
                if attempt == 1:
                    return None
        for row in data.get("row", []):
            if row.get("stationId") == STATION_ID:
                stock = pd.to_numeric(row.get("parkingBikeTotCnt"), errors="coerce")
                return int(stock) if pd.notna(stock) and stock >= 0 else None
        if start != 630 and len(data.get("row", [])) < 1000:
            break
    return None


def inputs(end):
    hours = pd.date_range(end=end, periods=168, freq="h")
    db_uri = (collect.ROOT / "observations.sqlite3").as_uri() + "?mode=ro"
    with sqlite3.connect(db_uri, uri=True) as db:
        actual = pd.read_sql_query("SELECT target, stock FROM actuals", db, parse_dates=["target"])
        forecasts = pd.read_sql_query("""
            SELECT f.issue, f.target, f.apparent, f.precipitation, s.forecast_base
            FROM forecasts AS f JOIN forecast_weather_sources AS s ON f.issue = s.issue
            WHERE s.provider = 'kma'
        """, db, parse_dates=["issue", "target", "forecast_base"])
    key = seoul_key()
    with ThreadPoolExecutor(max_workers=6) as pool:
        stocks = pd.Series(list(pool.map(lambda stamp: archived_stock(stamp, key), hours)), index=hours)
    stations = stocks.combine_first(actual.set_index("target")["stock"].reindex(hours))
    source = pd.Series(np.where(stocks.notna(), "서울시 시간대별 실측", "서울시 실시간 SQLite 실측"), index=hours)
    print(f"서울시 시간대별 실측 {stocks.notna().sum()} / {len(hours)}시간", flush=True)
    return hours, stations, source, forecasts


def cycle_for(issue):
    cutoff = issue - pd.Timedelta(minutes=15)
    midnight = cutoff.normalize()
    candidates = [midnight - pd.Timedelta(hours=1)]
    candidates += [midnight + pd.Timedelta(hours=hour) for hour in kma_weather.FORECAST_HOURS]
    return max(cycle for cycle in candidates if cycle <= cutoff)


def archive_forecast(cycle, service):
    try:
        items = kma_weather.get_items("getVilageFcst", cycle, service)
    except kma_weather.KmaWeatherError:
        return None
    if not items:
        return None
    rows = pd.DataFrame(items)
    rows["target"] = pd.to_datetime(
        rows["fcstDate"] + rows["fcstTime"], format="%Y%m%d%H%M"
    )
    frame = rows.pivot_table(index="target", columns="category", values="fcstValue", aggfunc="last")
    return kma_weather.weather_features(
        frame.reindex(columns=["TMP", "REH", "WSD", "PCP"]), "TMP", "REH", "WSD", "PCP"
    )


def replay(hours, stocks, sources, saved):
    service = kma_weather.config(collect.ENV_FILE)
    if service is None:
        raise ValueError("KMA_SERVICE_KEY is missing.")
    weather_columns = kma_weather.OUTPUT_COLUMNS
    saved = saved.rename(columns=dict(zip(["apparent", "precipitation"], weather_columns)))
    saved = {issue: frame.set_index("target") for issue, frame in saved.groupby("issue")}
    cycles = {cycle_for(issue) for issue in stocks.dropna().index if issue not in saved}
    # The KMA short-range endpoint retains recent forecast editions.
    cycles = sorted(c for c in cycles if c >= hours[-1] - pd.Timedelta(days=3))
    with ThreadPoolExecutor(max_workers=4) as pool:
        forecasts = dict(zip(cycles, pool.map(lambda c: archive_forecast(c, service), cycles)))
    observed = kma_weather.historical_observations(
        hours[0] - pd.Timedelta(days=2), hours[-1] - pd.Timedelta(hours=1), service
    )[weather_columns]
    bundle = joblib.load(collect.MODEL_PATH)
    if bundle.get("weather_source") != "kma":
        raise ValueError("The deployed model was not trained with KMA weather only.")
    summary = []
    with sqlite3.connect(":memory:") as db:
        collect.setup(db)
        for issue, stock in stocks.dropna().items():
            stamp = str(issue)
            db.execute("INSERT INTO actuals VALUES (?, ?, ?)", (stamp, int(stock), stamp))
            targets = pd.date_range(issue + pd.Timedelta(hours=1), periods=48, freq="h")
            cycle = cycle_for(issue)
            frame = forecasts.get(cycle)
            label = "기상청 과거 발표 예보"
            if issue in saved:
                frame = saved[issue]
                cycle = frame["forecast_base"].iloc[0]
                label = "SQLite 기상청 예보"
            weather = frame.reindex(targets)[weather_columns] if frame is not None else None
            if weather is None or weather.isna().any().any():
                recent = observed.loc[:issue - pd.Timedelta(hours=1)]
                values = [recent[column].dropna().iloc[-1] if recent[column].notna().any() else np.nan
                          for column in weather_columns]
                weather = pd.DataFrame([values] * len(targets), index=targets, columns=weather_columns)
                cycle = None
                label = "기상청 과거 관측 유지"
            if weather.isna().any().any():
                continue
            collect.predict(db, bundle, issue, stock, weather)
            db.execute("INSERT INTO forecast_weather_sources VALUES (?, 'kma', ?)",
                       (stamp, None if cycle is None else str(cycle)))
            summary.append((issue, stock, sources.loc[issue], label, cycle))
        rows = pd.read_sql_query("""
            SELECT issue AS 발행시각, target AS 목표시각, lead AS 몇시간뒤,
                   estimate AS 예측대수, base AS 기본예측, unadapted AS 달력보정예측,
                   apparent AS 체감온도, precipitation AS 시간강수량
            FROM forecasts ORDER BY issue, lead
        """, db, parse_dates=["발행시각", "목표시각"])
    metadata = pd.DataFrame(summary, columns=["발행시각", "시작실측", "시작실측출처", "기상입력", "기상예보발표시각"])
    rows = rows.merge(metadata, on="발행시각", validate="many_to_one")
    rows["목표실측"] = rows["목표시각"].map(stocks).astype("Int64")
    rows["목표실측출처"] = rows["목표시각"].map(sources.where(stocks.notna()))
    rows["오차"] = rows["예측대수"] - rows["목표실측"]
    rows["절대오차"] = rows["오차"].abs()
    rows["기존2시간뒤예측"] = rows["목표시각"].map(
        rows.loc[rows["몇시간뒤"].eq(2)].set_index("목표시각")["예측대수"]
    ).where(rows["몇시간뒤"].eq(1)).astype("Int64")
    return rows


def main():
    end = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).floor("h") - pd.Timedelta(hours=1)
    hours, stocks, sources, saved = inputs(end)
    rows = replay(hours, stocks, sources, saved)
    assert rows.groupby("발행시각")["몇시간뒤"].agg(list).map(lambda x: x == list(range(1, 49))).all()
    assert not rows.duplicated(["발행시각", "목표시각"]).any()
    assert ((rows["목표시각"] - rows["발행시각"]).dt.total_seconds() / 3600 == rows["몇시간뒤"]).all()
    assert (rows["시작실측"] == rows["발행시각"].map(stocks)).all()
    path = collect.ROOT / "rolling_7days_48h.csv"
    rows.to_csv(path, index=False, encoding="utf-8-sig")
    print(f"{hours[0]} ~ {hours[-1]} / 실측 {stocks.notna().sum()} / 발행 {rows['발행시각'].nunique()} / {len(rows)}행")
    print(rows.groupby("기상입력")["발행시각"].nunique().to_string())
    print(path)


if __name__ == "__main__":
    main()
