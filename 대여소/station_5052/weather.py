import csv

import numpy as np
import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .data import api_key

KMA = "https://apihub.kma.go.kr/api/typ01/url"
LAT, LON = 37.55974579, 126.8243866
WEATHER = ["적설깊이(cm)", "시간강수량(mm)", "체감온도(°C)", "풍향(deg)"]
WARNINGS = {"H": "폭염_특보", "Y": "황사_특보", "C": "한파_특보", "T": "태풍_특보"}
REGIONS = {"L1100300", "L1100000"}


def rows(session, service, key, **params):
    try:
        response = session.get(f"{KMA}/{service}.php", params={**params, "authKey": key}, timeout=(10, 25))
    except requests.RequestException as error:
        raise RuntimeError(f"기상청 {service} 연결 오류 ({type(error).__name__})") from None
    if response.status_code != 200:
        raise RuntimeError(f"기상청 {service} HTTP {response.status_code}")
    content = response.content.decode("utf-8", errors="replace")
    if "#START7777" not in content or "#7777END" not in content:
        raise RuntimeError(f"기상청 {service} 응답 형식 오류")
    return list(csv.reader(line for line in content.splitlines() if line.strip()[:12].isdigit()))


def warning_flags(events, origin):
    latest = {}
    for row in events:
        issued, effective, _, _, region, kind, level, command = (val.strip() for val in row[:8])
        if region not in REGIONS or kind not in WARNINGS or level not in {"2", "3"}:
            continue
        when = (pd.to_datetime(effective, format="%Y%m%d%H%M"), pd.to_datetime(issued, format="%Y%m%d%H%M"))
        previous = latest.get((region, kind))
        if max(when) <= origin and (previous is None or when >= previous[0]):
            latest[region, kind] = (when, command)
    return {
        name: int(any(kind == code and command in {"1", "2", "5", "6"}
                      for (_, kind), (_, command) in latest.items()))
        for code, name in WARNINGS.items()
    }


def get_weather(origin):
    key = api_key("KMA_API_KEY")
    with requests.Session() as session:
        session.mount("https://", HTTPAdapter(max_retries=Retry(
            total=3, backoff_factor=0.75, status_forcelist=(429, 502, 503, 504), raise_on_status=False,
        )))
        label = origin.strftime("%Y%m%d%H%M")
        grid = rows(
            session, "sfc_nc_var", key, tm1=(origin - pd.Timedelta(hours=1)).strftime("%Y%m%d%H%M"),
            tm2=label, lat=LAT, lon=LON, obs="sd_tot,rn_60m,ta_chi,wd_10m", itv=60, help=0,
        )
        record = next((row for row in grid if row[0].strip() == label), None)
        if record is None or len(record) < 5:
            raise ValueError(f"{origin} 격자 관측이 없습니다.")
        values = np.array(record[1:5], dtype=float)
        snow, rain, feels, wind = values
        if not np.isfinite(values).all() or min(snow, rain, wind) < 0 or feels <= -99 or wind > 360:
            raise ValueError(f"{origin} 격자 관측에 결측값이 있습니다.")
        events = []
        # 발효 중인 특보의 발표·해제 기록을 찾기 위한 조회 범위입니다.
        for start in pd.date_range(origin.normalize() - pd.Timedelta(days=70), origin, freq="14D"):
            end = min(start + pd.Timedelta(days=14, minutes=-1), origin)
            events.extend(rows(session, "wrn_met_data", key, reg=0,
                               tmfc1=start.strftime("%Y%m%d%H%M"), tmfc2=end.strftime("%Y%m%d%H%M"),
                               disp=0, help=0))
    return {**dict(zip(WEATHER, values)), **warning_flags(events, origin)}
