"""KMA village forecasts and hourly grid observations for the 2701 collector."""
import os
import re
from urllib.parse import unquote

import numpy as np
import pandas as pd
import requests

BASE_URL = "https://apihub.kma.go.kr/api/typ02/openApi/VilageFcstInfoService_2.0"
OUTPUT_COLUMNS = ["체감온도(℃)", "시간강수량(mm)"]
FORECAST_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)


class KmaWeatherError(Exception):
    """A key-safe KMA error message."""


def config(env_file):
    values = {}
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8-sig").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and not name.startswith("#"):
                values[name.strip()] = value.strip().strip('"' + "'")
    key = os.environ.get("KMA_SERVICE_KEY", values.get("KMA_SERVICE_KEY", "")).strip()
    if not key:
        return None
    x = int(os.environ.get("KMA_GRID_X", values.get("KMA_GRID_X", "57")))
    y = int(os.environ.get("KMA_GRID_Y", values.get("KMA_GRID_Y", "127")))
    return unquote(key), x, y


def get_items(operation, base, service):
    key, x, y = service
    try:
        response = requests.get(
            f"{BASE_URL}/{operation}",
            params={"authKey": key, "dataType": "JSON", "pageNo": 1, "numOfRows": 1000,
                    "base_date": base.strftime("%Y%m%d"), "base_time": base.strftime("%H%M"),
                    "nx": x, "ny": y},
            timeout=15,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        raise KmaWeatherError(f"{operation}: HTTP {status}" if status else f"{operation}: invalid/unavailable response") from None
    envelope = payload.get("response")
    if not isinstance(envelope, dict):
        raise KmaWeatherError(f"{operation}: unrecognized API response")
    code = str(envelope.get("header", {}).get("resultCode", "unknown"))
    if code not in ("00", "0000"):
        safe_code = code if re.fullmatch(r"[0-9]{1,4}", code) else "unknown"
        raise KmaWeatherError(f"{operation}: API result {safe_code}")
    body = envelope.get("body") or {}
    items = body.get("items") or {}
    return items.get("item", []) if isinstance(items, dict) else []


def precipitation_mm(value):
    text = str(value).strip()
    if text in {"강수없음", "강수 없음"}:
        return 0.0
    numbers = re.findall(r"\d+(?:\.\d+)?", text)
    if not numbers or text.startswith("-"):
        return np.nan
    first = float(numbers[0])
    if "미만" in text:
        return first / 2
    if len(numbers) > 1 and re.search(r"[~～]", text):
        return (first + float(numbers[1])) / 2
    return first


def weather_features(frame, temp, humidity, wind, precipitation):
    ta = pd.to_numeric(frame[temp], errors="coerce").where(lambda s: s.gt(-90))
    rh = pd.to_numeric(frame[humidity], errors="coerce").where(lambda s: s.between(0, 100))
    wind_ms = pd.to_numeric(frame[wind], errors="coerce").where(lambda s: s.ge(0))
    wet_bulb = (
        ta * np.arctan(0.151977 * np.sqrt(rh + 8.313659)) + np.arctan(ta + rh)
        - np.arctan(rh - 1.67633) + 0.00391838 * rh ** 1.5 * np.arctan(0.023101 * rh) - 4.686035
    )
    heat = -0.2442 + 0.55399 * wet_bulb + 0.45535 * ta - 0.0022 * wet_bulb ** 2 + 0.00278 * wet_bulb * ta + 3
    speed = (wind_ms * 3.6) ** 0.16
    chill = 13.12 + 0.6215 * ta - 11.37 * speed + 0.3965 * speed * ta
    cold_threshold = ta.le(10) & wind_ms.ge(1.3)
    cold = chill.where(cold_threshold, ta).where(ta.gt(10) | wind_ms.notna())
    return pd.DataFrame({
        OUTPUT_COLUMNS[0]: np.where(frame.index.month.isin(range(5, 10)), heat, cold),
        OUTPUT_COLUMNS[1]: frame[precipitation].map(precipitation_mm),
    }, index=frame.index)


def forecast(issue, observed_at, service):
    available_by = observed_at - pd.Timedelta(minutes=15)
    midnight = available_by.normalize()
    cycles = [midnight + pd.Timedelta(hours=hour) for hour in FORECAST_HOURS]
    cycles.insert(0, midnight - pd.Timedelta(hours=1))
    base = max(cycle for cycle in cycles if cycle <= available_by)
    targets = pd.date_range(issue + pd.Timedelta(hours=1), periods=48, freq="h")
    items = get_items("getVilageFcst", base, service)
    if not items:
        raise KmaWeatherError("Short-range forecast returned no hourly records.")
    rows = pd.DataFrame(items)
    rows["target"] = pd.to_datetime(rows["fcstDate"].astype(str) + rows["fcstTime"].astype(str).str.zfill(4), format="%Y%m%d%H%M")
    frame = rows.pivot_table(index="target", columns="category", values="fcstValue", aggfunc="last")
    features = weather_features(frame.reindex(index=targets, columns=["TMP", "REH", "WSD", "PCP"]),
                                "TMP", "REH", "WSD", "PCP")
    if features.isna().any().any():
        raise KmaWeatherError("The KMA forecast does not contain 48 complete hourly weather values.")
    return features, base


def observations(target, service):
    values = get_items("getUltraSrtNcst", target, service)
    if not values:
        return None
    fields = {row["category"]: row["obsrValue"] for row in values}
    frame = pd.DataFrame([fields], index=pd.DatetimeIndex([target])).reindex(columns=["T1H", "REH", "WSD", "RN1"])
    features = weather_features(frame, "T1H", "REH", "WSD", "RN1").iloc[0]
    return tuple(None if pd.isna(value) else float(value) for value in features)


def historical_observations(start, end, service):
    """Read hourly KST observations from KMA's Seoul ASOS station (108)."""
    key, _, _ = service
    try:
        response = requests.get(
            "https://apihub.kma.go.kr/api/typ01/url/kma_sfctm3.php",
            params={"authKey": key, "stn": 108, "help": 1,
                    "tm1": start.strftime("%Y%m%d%H%M"), "tm2": end.strftime("%Y%m%d%H%M")},
            timeout=30,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        status = getattr(exc.response, "status_code", None)
        raise KmaWeatherError(f"KMA Seoul ASOS: HTTP {status}" if status else "KMA Seoul ASOS request timed out or failed.") from None

    rows = []
    for line in response.text.splitlines():
        fields = line.split()
        if len(fields) >= 22 and re.fullmatch(r"\d{12}", fields[0]) and fields[1] == "108":
            rows.append([fields[index] for index in (0, 11, 13, 3, 16, 21)])
    if not rows:
        raise KmaWeatherError("KMA Seoul ASOS returned no hourly observations.")
    temperature, humidity, wind = "기온(℃)", "상대습도(%)", "풍속(m/s)"
    snow = "적설깊이(cm)"
    frame = pd.DataFrame(rows, columns=["일시", temperature, humidity, wind, "RN_DAY", snow])
    frame["일시"] = pd.to_datetime(frame["일시"], format="%Y%m%d%H%M")
    frame = frame.set_index("일시", verify_integrity=True).sort_index()
    frame = frame.apply(pd.to_numeric, errors="coerce")
    frame[temperature] = frame[temperature].where(frame[temperature].ne(-9.0))
    for column in (humidity, wind, "RN_DAY", snow):
        frame[column] = frame[column].where(frame[column].ge(0))
    stamps = frame.index.to_series()
    same_day = stamps.dt.normalize().eq(stamps.shift().dt.normalize())
    hourly = stamps.diff().eq(pd.Timedelta(hours=1))
    precipitation = frame.pop("RN_DAY").diff().where(same_day & hourly).where(lambda values: values.ge(0))
    frame[OUTPUT_COLUMNS[1]] = precipitation
    frame[OUTPUT_COLUMNS[0]] = weather_features(
        frame, temperature, humidity, wind, OUTPUT_COLUMNS[1]
    )[OUTPUT_COLUMNS[0]]
    return frame
