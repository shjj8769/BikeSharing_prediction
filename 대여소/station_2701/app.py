"""WSGI API for the existing station 2701 joblib model."""

# 작업일 2026-12-10 · 작업자 최현준
import argparse
from contextlib import closing
from functools import lru_cache
import json
import logging
import os
from pathlib import Path
import sqlite3
import sys
from threading import Lock
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

import joblib
import pandas as pd
from requests import RequestException

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = ROOT / "Data" / "2701_hourly_runtime"
sys.path.insert(0, str(RUNTIME))
import collect
import kma_weather

KST = "Asia/Seoul"
MODEL_PATH = RUNTIME / "model.joblib"
MAX_HOURS = 48
MODEL_LOCK = Lock()
LOGGER = logging.getLogger(__name__)


class InvalidRequest(ValueError):
    """Invalid forecast query."""


@lru_cache(maxsize=1)
def load_model():
    # Load only the trusted local artifact produced by the training pipeline.
    bundle = joblib.load(MODEL_PATH)
    if bundle.get("weather_source") != "kma":
        raise RuntimeError("Expected the station 2701 KMA model.")
    return bundle


def kst_iso(stamp):
    return pd.Timestamp(stamp).tz_localize(KST).isoformat()


def forecast_rows(issue, observed_at, stock, weather, database_path=None):
    with closing(sqlite3.connect(":memory:")) as scratch:
        if database_path is None:
            collect.setup(scratch)
        else:
            uri = Path(database_path).expanduser().resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True, timeout=5)) as stored:
                stored.backup(scratch)
            scratch.execute("DELETE FROM actuals WHERE observed_at > ?", (str(observed_at),))
            scratch.execute("DELETE FROM forecasts WHERE issue >= ?", (str(issue),))
        with MODEL_LOCK:
            collect.predict(scratch, load_model(), issue, stock, weather)
        return scratch.execute("""
            SELECT target, lead, estimate FROM forecasts
            WHERE issue = ? ORDER BY lead
        """, (str(issue),)).fetchall()


def parse_options(query):
    params = parse_qs(query, keep_blank_values=True)
    if params.keys() - {"hours", "target"} or any(len(v) != 1 for v in params.values()):
        raise InvalidRequest("Use at most one hours or target parameter.")
    if "target" in params:
        if "hours" in params:
            raise InvalidRequest("Supply either hours or target.")
        try:
            stamp = pd.Timestamp(params["target"][0])
            if stamp.tzinfo is not None:
                stamp = stamp.tz_convert(KST).tz_localize(None)
            if pd.isna(stamp) or stamp != stamp.floor("h"):
                raise ValueError
        except (ValueError, OverflowError):
            raise InvalidRequest("target must be a whole hour in ISO 8601 format.") from None
        return None, stamp
    try:
        hours = int(params.get("hours", [str(MAX_HOURS)])[0])
        if not 1 <= hours <= MAX_HOURS:
            raise ValueError
    except ValueError:
        raise InvalidRequest("hours must be an integer from 1 to 48.") from None
    return hours, None


def forecast_payload(hours=MAX_HOURS, target=None):
    service = kma_weather.config(collect.ENV_FILE)
    if service is None:
        raise RuntimeError("KMA configuration is missing.")
    observed_at, stock = collect.get_station()
    now = pd.Timestamp.now(tz=KST).tz_localize(None)
    if abs(now - observed_at) > pd.Timedelta(minutes=10):
        raise kma_weather.KmaWeatherError("The latest stock observation is stale.")
    issue = observed_at.floor("h")
    if target is not None and not issue < target <= issue + pd.Timedelta(hours=MAX_HOURS):
        raise InvalidRequest("target must be 1–48 hours after the current issue hour.")

    weather, forecast_base = kma_weather.forecast(issue, observed_at, service)
    database_path = os.environ.get("STATION_2701_DATABASE") or None
    rows = forecast_rows(issue, observed_at, stock, weather, database_path)
    forecasts = [
        {"target": kst_iso(row_target), "lead_time": lead, "estimate": estimate}
        for row_target, lead, estimate in rows
        if (pd.Timestamp(row_target) == target if target is not None else lead <= hours)
    ]
    return {
        "station_number": 2701,
        "station_id": "ST-1718",
        "issue": kst_iso(issue),
        "observed_at": kst_iso(observed_at),
        "stock": stock,
        "forecast_base": kst_iso(forecast_base),
        "online_residual_correction": database_path is not None,
        "forecasts": forecasts,
    }


def application(environ, start_response):
    if environ.get("PATH_INFO") != "/stations/2701/forecast":
        status, payload = "404 Not Found", {"error": "Route not found."}
    elif environ.get("REQUEST_METHOD") != "GET":
        status, payload = "405 Method Not Allowed", {"error": "Use GET."}
    else:
        try:
            hours, target = parse_options(environ.get("QUERY_STRING", ""))
            status, payload = "200 OK", forecast_payload(hours, target)
        except InvalidRequest as error:
            status, payload = "400 Bad Request", {"error": str(error)}
        except (RequestException, kma_weather.KmaWeatherError, ValueError) as error:
            LOGGER.warning("Upstream station or weather data unavailable (%s).", type(error).__name__)
            status, payload = "503 Service Unavailable", {"error": "Current station or KMA data is unavailable."}
        except (OSError, RuntimeError, sqlite3.Error) as error:
            LOGGER.error("Station forecast configuration or storage error (%s).", type(error).__name__)
            status, payload = "500 Internal Server Error", {"error": "Forecast service is not ready."}
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = [("Content-Type", "application/json; charset=utf-8"),
               ("Content-Length", str(len(body))), ("Cache-Control", "no-store")]
    if status.startswith("405"):
        headers.append(("Allow", "GET"))
    start_response(status, headers)
    return [body]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8701, type=int)
    args = parser.parse_args()
    load_model()
    with make_server(args.host, args.port, application) as server:
        print(f"2701 forecast API listening on {args.host}:{args.port}", flush=True)
        server.serve_forever()
