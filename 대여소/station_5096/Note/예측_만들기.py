# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""저장한 5096 모델(../model.joblib)로 지금부터 1~48시간 뒤를 예측해 ../../../Data/5096/5096_2026_48시간예측.csv 로 저장합니다.

  수량 : 수량 파일들(+ 통합 DB)의 5096 기록. 빈 시간은 앞뒤 수량으로 선형 보간 (2728과 같음)
  날씨 : Open-Meteo ecmwf_ifs (학습과 같은 출처). 지난 며칠 + 앞으로 며칠
  ①②  : 지난 이력 구간의 ŷ·오차도 저장한 모델로 다시 계산 (평일 = 평일 모델, 토·일·공휴일 = 주말 모델)
  ③④⑤ : 맞힐 시각이 평일이면 그 구간(새벽·활동·저녁)의 k시간 뒤 모델, 토·일·공휴일이면 주말 통합 모델

실행 (Note 폴더에서):
    python 예측_만들기.py                       지금 = 수량 기록의 마지막 시각
    python 예측_만들기.py "2026-12-11 13:00"    지금을 직접 지정 (그 시각 수량이 있어야 함)
"""

import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import joblib                                                     # noqa: E402
import pandas as pd                                               # noqa: E402

NOTE = Path(__file__).resolve().parent
ROOT = NOTE.parents[1]                                            # 대여소/
sys.path.insert(0, str(NOTE))
sys.path.insert(0, str(ROOT))
import 날씨                                                        # noqa: E402
import 예측                                                        # noqa: E402
from station_5096 import data                                     # noqa: E402

이력일수 = 9                     # 지난 이력에 필요한 날씨 (7일 rolling + 48시간 앞 '어제' 값 → 넉넉히 9일)


def 수량_시리즈():
    q = data.read_counts()
    s = pd.Series(q["대여가능수량"].to_numpy(float), pd.DatetimeIndex(q["시각"]))
    db = DB()
    if db:
        try:                                                         # 2728과 같이 DB 값을 먼저 쓰고, DB에 없는 시각만 CSV
            s = pd.concat([db.수량_읽기(data.STATION), s])
        except Exception as e:
            print(f"[DB] 수량 읽기 못 함 → CSV만 사용: {type(e).__name__} {e}", flush=True)
    return s[~s.index.duplicated()].sort_index()


def 날씨_받기(시작, 끝):
    """시작 ~ 끝 시간별 날씨. 최근이면 예보 API(past_days), 오래된 시각이면 아카이브"""
    오늘 = pd.Timestamp.now(tz="Asia/Seoul").tz_localize(None).normalize()
    if 시작 >= 오늘 - pd.Timedelta(days=90) and 끝 <= 오늘 + pd.Timedelta(days=4, hours=23):
        w = 날씨.예보(지난일수=(오늘 - 시작.normalize()).days, 앞일수=(끝.normalize() - 오늘).days + 1)
    else:
        w = 날씨.지난날씨(시작.strftime("%Y-%m-%d"), 끝.strftime("%Y-%m-%d"))
    return w.loc[시작:끝]


def main(지금=None):
    시작시각 = time.time()
    s = 수량_시리즈()
    if s.empty:
        raise SystemExit("5096 수량 기록이 없습니다.")
    지금 = pd.Timestamp(지금) if 지금 is not None else s.index.max()
    if 지금 != 지금.floor("h") or 지금 not in s.index:
        raise SystemExit(f"{지금} 정시 5096 실제 수량이 없습니다. (마지막 기록 {s.index.max()})")
    s = s[:지금]

    # 빈 시간 보간 (2728 예측_만들기.py와 같음): 수집이 빠진 시간이 있으면 앞뒤 수량으로 선형 보간
    시간축 = pd.date_range(s.index.min(), 지금, freq="h")
    빠짐 = 시간축.difference(s.index)
    s = s.reindex(시간축).interpolate().round()
    if len(빠짐):
        print(f"빈 시간 {len(빠짐)}개 보간: {빠짐[0]} ~ {빠짐[-1]}", flush=True)

    # 표 끝 = 48시간 뒤의 다음날 23시: 그날 시간대 강수 합계와 '다음날_쉬는날'이 잘리지 않게 (노트북 학습 표처럼)
    끝 = (지금 + pd.Timedelta(hours=48)).normalize() + pd.Timedelta(days=1, hours=23)
    w = 날씨_받기((지금 - pd.Timedelta(days=이력일수)).normalize(), 끝)
    data.write_csv(w.reset_index(), data.WEATHER_FILE)
    필요 = w.loc[지금 - pd.Timedelta(days=이력일수 - 1):지금 + pd.Timedelta(hours=48)]
    if 필요.isna().any().any() or len(필요) < 24 * (이력일수 - 1) + 49:
        raise SystemExit("날씨가 비어 있습니다 (Open-Meteo 응답 확인).")

    bundle = joblib.load(data.MODEL_FILE)
    표 = 예측.표_만들기(bundle, s[s.index >= 지금 - pd.Timedelta(days=21)], w, 끝)      # 최근 3주 수량이면 충분 (rolling 최대 7일 + 48시간)
    결과 = 예측.앞으로_48시간(bundle, 표, 지금)
    data.write_csv(결과, data.PREDICTION_FILE)
    print(f"저장: {data.PREDICTION_FILE.name} (기준 {지금}, {len(결과)}행, 평일 {int((결과['종류'] == '평일').sum())}·주말 {int((결과['종류'] == '주말').sum())}, "
          f"{time.time() - 시작시각:.0f}초)", flush=True)

    db = DB()                                                         # 48시간 중 1~4시간 뒤만 DB 수량기록 예측_1h~4h에 저장 (2728과 같음)
    if db:
        try:
            print(f"[DB] 1~4시간 뒤 예측 {db.예측_저장(data.STATION, 결과)}칸 저장", flush=True)
        except Exception as e:
            print(f"[DB] 예측 저장 못 함 (CSV는 저장됨): {type(e).__name__} {e}", flush=True)
    return 결과


def DB():
    """대여소/db.py 불러오기. 없거나 실패하면 None (CSV만으로 진행)"""
    try:
        import db
        return db
    except Exception as e:
        print(f"[DB] 연결 모듈 불러오기 실패 → CSV만 사용: {type(e).__name__} {e}", flush=True)
        return None


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else None)
