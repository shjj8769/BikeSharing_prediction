"""Collect station 2701 observations and issue hourly 48-hour forecasts in KST."""
import argparse
from contextlib import closing
from email.utils import parsedate_to_datetime
import sqlite3
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import requests

import kma_weather

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT.parent.parent / ".env"
MODEL_PATH = ROOT.parent.parent / "대여소" / "station_2701" / "model.joblib"
WEATHER = {"apparent_temperature": "체감온도(℃)", "precipitation": "시간강수량(mm)"}
STATION_URL = "https://www.bikeseoul.com/app/station/getStationRealtimeStatus.do"


def get_station():
    response = requests.get(
        STATION_URL, params={"stationGrpSeq": "ALL", "tabId": "0"}, timeout=20,
    )
    response.raise_for_status()
    observed_at = pd.Timestamp(parsedate_to_datetime(response.headers["Date"])).tz_convert("Asia/Seoul").tz_localize(None)
    matches = [
        row for dataset in response.json().values() if isinstance(dataset, list)
        for row in dataset if row.get("stationId") == "ST-1718"
    ]
    if len(matches) != 1:
        raise ValueError("Official station 2701 stock was not uniquely identified.")
    fields = ("parkingBikeTotCnt", "parkingQRBikeCnt", "parkingELECBikeCnt")
    return observed_at, sum(int(matches[0][key]) for key in fields)


def calendar_delta(bundle, target, lead):
    keys = {"리드타임": lead, "시간": target.hour, "월": target.month,
            "분기": target.quarter, "목표 휴무": target.weekday() >= 5}
    key = tuple(keys[column] for column in bundle["calendar_columns"])
    delta = 0.0
    for name in ("calendar_2024", "calendar_2025_combined"):
        estimates = bundle[name]
        prior = estimates["prior"].get(lead, 0.0)
        group = estimates["group"]
        if key in group.index:
            mean, count = group.loc[key, ["mean", "size"]]
            prior = (count * mean + 24 * prior) / (count + 24)
        delta += bundle["calendar_strength"] * prior
    return delta


def flow_inputs(target, weather, columns):
    feature = dict(weather)
    feature["주말 여부"] = target.weekday() >= 5
    for hour in range(24):
        feature[f"시간_{hour:02d}"] = int(target.hour == hour)
    return pd.DataFrame([feature], columns=columns)


def setup(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS actuals (target TEXT PRIMARY KEY, stock INTEGER NOT NULL, observed_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS kma_observations (
          target TEXT PRIMARY KEY, apparent REAL, precipitation REAL
        );
        CREATE TABLE IF NOT EXISTS forecast_weather_sources (
          issue TEXT PRIMARY KEY, provider TEXT NOT NULL, forecast_base TEXT
        );
        CREATE TABLE IF NOT EXISTS forecasts (
          issue TEXT, target TEXT, lead INTEGER, base REAL, unadapted REAL,
          estimate INTEGER, typical REAL, apparent REAL, precipitation REAL,
          PRIMARY KEY (issue, target)
        );
    """)


def online_offsets(db, issue):
    records = pd.read_sql_query("""
        SELECT f.lead, a.stock - f.unadapted AS residual
        FROM forecasts f JOIN actuals a ON a.target = f.target
        JOIN forecast_weather_sources s ON s.issue = f.issue AND s.provider = 'kma'
        WHERE f.target <= ? AND f.target > ? AND f.issue < ?
    """, db, params=(str(issue), str(issue - pd.Timedelta(days=7)), str(issue)))
    means = records.groupby("lead")["residual"].agg(["median", "size"])
    return (means["median"] * means["size"] / (means["size"] + 12)).to_dict()


def predict(db, bundle, issue, stock, weather):
    previous = float(stock)
    offsets = online_offsets(db, issue)
    historical = bundle["historical_stock"]
    typical = historical.groupby(historical["일시"].dt.hour)["대여가능수량"].mean()
    rows = []
    for lead in range(1, 49):
        target = issue + pd.Timedelta(hours=lead)
        target_weather = weather.loc[target, list(WEATHER.values())]
        if target_weather.isna().any():
            raise ValueError(f"Missing forecast weather at {target}.")
        x = flow_inputs(target, target_weather, bundle["cycle_weather_features"])
        counts = [max(0, model.predict(x)[0]) for model in (
            bundle["learned_flow_base"][kind] for kind in ("대여", "반납")
        )]
        angle = 2 * np.pi * target.hour / 24
        features = pd.DataFrame([[previous, *counts, np.sin(angle), np.cos(angle)]],
                                columns=bundle["stock_features"])
        group = bundle["stock_groups"][target.hour // 6]
        previous = max(0, bundle["stock_base_with_secondary"][group].predict(features)[0])
        unadapted = previous + calendar_delta(bundle, target, lead)
        forecast = int(np.floor(max(0, unadapted + offsets.get(lead, 0)) + 0.5))
        rows.append((str(issue), str(target), lead, previous, unadapted, forecast,
                     float(typical[target.hour]), *target_weather.astype(float)))
    db.executemany("INSERT OR IGNORE INTO forecasts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)


def report(db, issue):
    forecasts = pd.read_sql_query("""
        SELECT f.lead, f.target, f.estimate, f.typical, a.stock AS actual,
               s.provider AS weather_source, s.forecast_base
        FROM forecasts f LEFT JOIN actuals a ON a.target = f.target
        LEFT JOIN forecast_weather_sources s ON s.issue = f.issue
        WHERE f.issue = ? AND s.provider = 'kma' ORDER BY f.lead
    """, db, params=(str(issue),))
    forecasts.to_csv(ROOT / "latest_forecast.csv", index=False)
    paired = pd.read_sql_query("""
        SELECT f.lead, ABS(a.stock - f.estimate) AS absolute_error,
               f.apparent, f.precipitation, a.stock,
               ABS(f.apparent - k.apparent) AS apparent_error,
               ABS(f.precipitation - k.precipitation) AS precipitation_error
        FROM forecasts f JOIN actuals a ON f.target = a.target
        JOIN forecast_weather_sources s ON s.issue = f.issue AND s.provider = 'kma'
        LEFT JOIN kma_observations k ON k.target = f.target
    """, db)
    if not paired.empty:
        paired.groupby("lead").agg(
            observations=("absolute_error", "size"), MAE=("absolute_error", "mean"),
            apparent_temperature_MAE=("apparent_error", "mean"),
            precipitation_MAE=("precipitation_error", "mean"),
        ).to_csv(ROOT / "matured_scores.csv")
        paired.corr(min_periods=12).to_csv(ROOT / "weather_correlations.csv")
    print(forecasts.to_string(index=False))


def refresh(database_path):
    """Collect one observation and publish one complete 48-hour forecast."""
    observed_at, stock = get_station()
    if abs(pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None) - observed_at) > pd.Timedelta(minutes=10):
        raise ValueError(f"Stale or invalid station API response: {observed_at} KST")
    issue = observed_at.floor("h")
    print(f"Station 2701 stock: {stock} at {observed_at} KST; model issue hour: {issue} KST")
    with closing(sqlite3.connect(database_path, timeout=30)) as db:
        setup(db)
        db.execute("INSERT OR IGNORE INTO actuals VALUES (?, ?, ?)", (str(issue), stock, str(observed_at)))
        db.commit()  # Keep the stock observation even if a weather request fails.
        stock, stored_at = db.execute(
            "SELECT stock, observed_at FROM actuals WHERE target = ?", (str(issue),)
        ).fetchone()
        observed_at = pd.Timestamp(stored_at)

        service = kma_weather.config(ENV_FILE)
        if service is None:
            raise kma_weather.KmaWeatherError("KMA_SERVICE_KEY is required in .env.")
        # At xx:05, use already published observations and backfill recent gaps.
        for hours_back in range(1, 4):
            target = issue - pd.Timedelta(hours=hours_back)
            if db.execute("SELECT 1 FROM kma_observations WHERE target = ?", (str(target),)).fetchone():
                continue
            try:
                observation = kma_weather.observations(target, service)
            except kma_weather.KmaWeatherError as error:
                print(f"KMA observation unavailable for {target}: {error}")
                continue
            if observation is not None and all(value is not None for value in observation):
                db.execute("INSERT OR IGNORE INTO kma_observations VALUES (?, ?, ?)", (str(target), *observation))
        db.commit()
        weather, kma_base = kma_weather.forecast(issue, observed_at, service)
        source, forecast_base = "kma", str(kma_base)
        print(f"Weather source: KMA, forecast cycle {kma_base} KST.")

        # Serialize same-hour writes when a scheduler and a manual update overlap.
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM forecasts WHERE issue = ? LIMIT 1", (str(issue),)).fetchone() is None:
            bundle = joblib.load(MODEL_PATH)
            if bundle.get("weather_source") != "kma":
                raise ValueError("The model must be trained with KMA weather only.")
            predict(db, bundle, issue, stock, weather)
            db.execute("INSERT INTO forecast_weather_sources VALUES (?, ?, ?)", (str(issue), source, forecast_base))
        db.commit()
    return issue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", help="Stop collecting after this KST timestamp.")
    args = parser.parse_args()
    now = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None)
    if args.until and now >= pd.Timestamp(args.until):
        return
    database_path = ROOT / "observations.sqlite3"
    issue = refresh(database_path)
    with closing(sqlite3.connect(database_path, timeout=30)) as db:
        report(db, issue)


if __name__ == "__main__":
    main()
