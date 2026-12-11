# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 날씨: Open-Meteo ecmwf_ifs (학습 데이터 magok_weather_hourly_*.csv와 같은 출처·모델, 인증키 없음).

- 운영 : 예보 API(api.open-meteo.com/v1/forecast)에 models=ecmwf_ifs, past_days 로 지난 며칠 + 앞으로 며칠을 한 번에 받음
         (지난 날짜 값은 아카이브와 똑같음. 2026-12-01~11 264시간 비교, 6개 항목 차이 0)
- 검증 : 아카이브 API(archive-api.open-meteo.com) — 노트북 셀 15·22와 같은 호출
칸 이름·단위는 노트북과 같음 (적설 m → cm).
"""

import time

import pandas as pd
import requests

위도, 경도 = 37.56, 126.83
항목 = "temperature_2m,apparent_temperature,precipitation,snow_depth,wind_speed_10m,relative_humidity_2m"
공통 = dict(latitude=위도, longitude=경도, models="ecmwf_ifs", wind_speed_unit="ms", timezone="Asia/Seoul", hourly=항목)


def _받기(주소, params, 횟수=4):
    오류 = None
    for 번 in range(횟수):
        try:
            r = requests.get(주소, params=params, timeout=60)
            if r.status_code == 200 and "hourly" in r.json():
                return r.json()["hourly"]
            오류 = f"HTTP {r.status_code} {r.text[:200]}"
        except (requests.RequestException, ValueError) as e:
            오류 = type(e).__name__
        time.sleep(5 * (번 + 1))
    raise RuntimeError(f"Open-Meteo 날씨 받기 실패: {오류}")


def _표(h):
    """노트북 셀 15의 w26 만들기 그대로"""
    return pd.DataFrame({"기온": h["temperature_2m"], "체감온도": h["apparent_temperature"], "시간강수량(mm)": h["precipitation"],
                         "적설깊이(cm)": pd.Series(h["snow_depth"], dtype=float).fillna(0).values * 100,     # m → cm
                         "풍속(m/s)": h["wind_speed_10m"], "상대습도(%)": h["relative_humidity_2m"]},
                        index=pd.to_datetime(h["time"])).astype(float).rename_axis("일시")


def 지난날씨(시작일, 끝일):
    """아카이브 (노트북 검증용). 날짜는 'YYYY-MM-DD'"""
    return _표(_받기("https://archive-api.open-meteo.com/v1/archive", 공통 | dict(start_date=시작일, end_date=끝일)))


def 예보(지난일수=10, 앞일수=4):
    """오늘 0시 기준 지난일수 전 ~ 앞일수 뒤(오늘 포함) 시간별 날씨"""
    return _표(_받기("https://api.open-meteo.com/v1/forecast", 공통 | dict(past_days=지난일수, forecast_days=앞일수)))
