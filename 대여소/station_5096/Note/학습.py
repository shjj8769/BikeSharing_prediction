# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 최종 학습: 2023~2025 전체로 평일·주말 모델을 학습해서 ../model.joblib 하나에 저장합니다.

노트북 셀 15·16(평일)과 셀 26·31·32(주말)를 학습 부분만 그대로 따라 합니다.
  ① 대여·반납 LGBM 2개 + ② 수량 ŷ 보팅 7개   평일·주말 각각 (train 행의 값은 월 단위 교차예측)
  ③④⑤ 평일: 구간(새벽·활동·저녁) × k(1~48)마다 빠짐 AI + 부품 4개
         섞는 비율은 k = 1,2,3,4,5,6,9,12,18,24,36,48 에서만 train 안 교차예측(NNLS)으로 구하고,
         나머지 k는 가장 가까운 k의 비율을 씀 (노트북 셀 16과 같은 방식)
  주말: k(1~48)마다 통합 LGBM1 하나

실행 (Note 폴더에서, Anaconda base 같은 노트북 환경):
    python 학습.py
오래 걸립니다 (약 1시간 20분). k 하나 끝날 때마다 ../../../Data/5096/_학습중/ 에 저장하므로
중간에 멈춰도 다시 실행하면 이어서 합니다. 다 끝나면 _학습중 폴더는 지워도 됩니다.
"""

import os
import platform
import sys
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import joblib                                                     # noqa: E402
import numpy as np                                                # noqa: E402
import pandas as pd                                               # noqa: E402

NOTE = Path(__file__).resolve().parent
sys.path.insert(0, str(NOTE))
import 모델 as M                                                   # noqa: E402

DATA = NOTE.parents[2] / "Data" / "5096"
WORK = DATA / "_학습중"
MODEL_FILE = NOTE.parent / "model.joblib"


def 학습표():
    """셀 1·3·15(평일 ①②)·26·31(주말 ①②)과 같은 표. 2023~25 + 2026-01-01 하루(빈 행)"""
    # 셀 1
    stock = pd.read_csv(DATA / "target_5096.csv", parse_dates=["일시"]).set_index("일시")["대여가능수량"].asfreq("h")
    weather = pd.read_csv(DATA / "magok_weather_hourly_2023-07_2025-12_kr_v2.csv", parse_dates=["일시"]).set_index("일시")
    team = pd.concat([pd.read_csv(DATA / f"{s}_5096_{seg}.csv", parse_dates=["일시"]).assign(set=s)
                      for seg in M.SEGMENTS for s in ["train", "valid"]]).set_index("일시").sort_index()
    df = pd.DataFrame({"y": stock})
    df = df.join(weather.rename(columns={"기온(℃)": "기온", "체감온도(℃)": "체감온도", "강수량(mm)": "시간강수량(mm)",
                                         "습도(%)": "상대습도(%)"})[M.WEATHER])
    df = df.join(team[["구간", "set", "대여수", "반납수"]])
    # 노트북 셀 15·31은 2023~25 뒤에 2026 행을 붙여서 학습했음. 그래서 2025-12-31 행의 '다음날_쉬는날'이 1(2026-01-01 공휴일)
    # → 같은 값이 되도록 2026-01-01 하루를 빈 행으로 붙임 (학습 행은 2025년까지 그대로)
    df = df.reindex(pd.date_range(df.index.min(), "2026-01-01 23:00", freq="h"))
    df[["예측_대여", "예측_반납", "ŷ"]] = np.nan

    # 셀 3: [기본] 21개, 쉬는 날 = 팀 CSV에 없는 날
    M.add_base_columns(df)
    workdays = set(team.index.normalize())                       # 노트북 WORKDAYS
    df["쉬는날"] = (~pd.Series(df.index.normalize(), index=df.index).isin(workdays)).astype(int)
    weekday = df["구간"].notna()

    # 셀 15: 평일 ①② (2023~25 평일 전체, train 행은 교차예측)
    t = time.time()
    평일입력 = M.입력모델_학습(df, weekday & df["set"].isin(["train", "valid"]), M.BASE)
    df["오차"] = df["y"] - df["ŷ"]
    print(f"[①② 평일] {weekday.sum()}시간, {time.time() - t:.0f}초", flush=True)

    # 셀 26: 주말·공휴일 행, 대여·반납 수는 원본 이용 기록에서 시간별로 셈
    rent = pd.read_csv(DATA / "대여_5096_LG사이언스파크_E14동.csv", usecols=["대여일시"], parse_dates=["대여일시"])["대여일시"].dt.floor("h").value_counts()
    back = pd.read_csv(DATA / "반납_5096_LG사이언스파크_E14동.csv", usecols=["반납일시"], parse_dates=["반납일시"])["반납일시"].dt.floor("h").value_counts()
    dfw = df.copy()
    dn, hh = dfw.index.normalize(), dfw.index.hour
    weekend = pd.Series(((dfw.index.dayofweek >= 5) | M.공휴일인가(dn)) & ~dn.isin(workdays) & (dfw.index < "2026-01-01"),
                        index=dfw.index) & dfw["y"].notna()
    dfw["구간"] = np.where(weekend, np.select([hh < 8, hh < 20], ["새벽", "활동"], "저녁"), None)
    dfw.loc[weekend, "set"] = np.where(dfw.index[weekend] < "2025-01-01", "train", "valid")
    dfw.loc[weekend, "대여수"] = rent.reindex(dfw.index[weekend]).fillna(0).values
    dfw.loc[weekend, "반납수"] = back.reindex(dfw.index[weekend]).fillna(0).values
    M.add_weekend_columns(dfw)

    # 셀 31: 주말 ①② (2023~25 주말 전체, 교차예측). 평일 행은 평일 모델 값 그대로
    t = time.time()
    주말입력 = M.입력모델_학습(dfw, weekend & dfw["set"].isin(["train", "valid"]), M.BASE_W)
    dfw["오차"] = dfw["y"] - dfw["ŷ"]
    print(f"[①② 주말] {weekend.sum()}시간, {time.time() - t:.0f}초", flush=True)
    return df, weekday, dfw, weekend, 평일입력, 주말입력


def k_학습(df, weekday, dfw, weekend, k):
    """셀 16(평일 구간별)과 셀 32(주말 통합)의 학습 부분"""
    out = {}
    z = M.make_features(df, weekday, k)
    for seg in M.SEGMENTS:
        d = z[z["구간"] == seg]
        train = d[d["set"].isin(["train", "valid"])].copy()
        train["빠질확률"], clf = M.빠짐AI_학습(train)
        train["빠질대수"] = train["빠질확률"] * train["지금_수량"]
        out[seg] = {"빠짐AI": clf, "부품": M.부품_학습(train, k), "행수": len(train),
                    "비율": M.섞는비율_학습(train, k) if k in M.HOURS else None}
    zw = M.make_features(dfw, weekend, k)
    out["주말"] = {"모델": M.주말_학습(zw[zw["set"].isin(["train", "valid"])]), "행수": int(zw["set"].isin(["train", "valid"]).sum())}
    return out


def 버전들():
    import lightgbm, scipy, sklearn, xgboost
    return {"python": platform.python_version(), "numpy": np.__version__, "pandas": pd.__version__, "scikit-learn": sklearn.__version__,
            "lightgbm": lightgbm.__version__, "xgboost": xgboost.__version__, "scipy": scipy.__version__, "joblib": joblib.__version__}


def main():
    WORK.mkdir(exist_ok=True)
    시작 = time.time()
    입력파일 = WORK / "입력.joblib"
    if 입력파일.exists():
        df, weekday, dfw, weekend, 평일입력, 주말입력 = joblib.load(입력파일)
        print("[①②] 저장해 둔 것 불러옴", flush=True)
    else:
        df, weekday, dfw, weekend, 평일입력, 주말입력 = 학습표()
        joblib.dump((df, weekday, dfw, weekend, 평일입력, 주말입력), 입력파일)

    # 기본: K_TRAIN(12개).  python 학습.py 전부 → 1~48.  python 학습.py 1 2 → 그 k만 (시험용, 모델 파일은 안 만듦)
    시험 = [int(a) for a in sys.argv[1:] if a.isdigit()]
    ks = 시험 or (M.K_ALL if "전부" in sys.argv else M.K_TRAIN)
    for i, k in enumerate(ks):
        파일 = WORK / f"k{k:02d}.joblib"
        if 파일.exists():
            continue
        t = time.time()
        joblib.dump(k_학습(df, weekday, dfw, weekend, k), 파일)
        print(f"[k={k:2d}] {time.time() - t:.0f}초  (누적 {(time.time() - 시작) / 60:.0f}분, {i + 1}/{len(ks)})", flush=True)

    if 시험 or not all((WORK / f"k{k:02d}.joblib").exists() for k in M.K_TRAIN):
        print("일부 k만 학습함 → model.joblib 은 만들지 않음 (검증.py --부분 으로 확인 가능)", flush=True)
        return
    joblib.dump(묶기(), MODEL_FILE, compress=3)
    print(f"저장: {MODEL_FILE} ({os.path.getsize(MODEL_FILE) / 1e6:.0f}MB), 전체 {(time.time() - 시작) / 60:.0f}분", flush=True)


def 묶기(ks=None):
    """_학습중 폴더의 결과를 모델 파일 하나(dict)로 묶음. ks: 묶을 k (기본: 학습해 둔 k 전부)"""
    df, weekday, dfw, weekend, 평일입력, 주말입력 = joblib.load(WORK / "입력.joblib")
    구간모델, 비율, 주말모델, 행수 = {}, {}, {}, {}
    for k in ks or sorted(int(p.stem[1:]) for p in WORK.glob("k??.joblib")):
        r = joblib.load(WORK / f"k{k:02d}.joblib")
        for seg in M.SEGMENTS:
            구간모델[(seg, k)] = {"빠짐AI": r[seg]["빠짐AI"], "부품": r[seg]["부품"]}
            행수[(seg, k)] = r[seg]["행수"]
            if r[seg]["비율"] is not None:
                비율[(seg, k)] = r[seg]["비율"]
        주말모델[k] = r["주말"]["모델"]
        행수[("주말", k)] = r["주말"]["행수"]
    # '빠진뒤_시간'(마지막으로 25대 이상 빠진 뒤 몇 시간)은 2026 이력에 빠짐이 없으면 2025년 기록까지 거슬러 올라가므로
    # 2025-11 ~ 12 수량을 같이 저장 (노트북 셀 16·32에서도 2023~25 수량이 앞에 붙어 있었음)
    이전수량 = df.loc["2025-11-01":"2025-12-31 23:00", "y"]
    assert ((이전수량.ffill(limit=3).diff(1) <= -25)).any(), "2025-11~12에 빠짐 기록이 없음"
    return {
        "schema": 1, "station": M.STATION, "만든시각": pd.Timestamp.now().isoformat(timespec="seconds"), "버전": 버전들(),
        "학습기간": "2023-07 ~ 2025-12 (평일 = 팀 CSV에 있는 날, 주말 = 토·일·공휴일)",
        "평일입력": 평일입력, "주말입력": 주말입력, "구간모델": 구간모델, "비율": 비율, "주말모델": 주말모델,
        "이전수량": 이전수량, "학습행수": 행수,
        "feature": {"BASE": M.BASE, "INPUT": M.INPUT, "DROP_FEATURES": M.DROP_FEATURES, "F13": M.F13,
                    "BASE_W": M.BASE_W, "F13_W": M.F13_W},
    }


if __name__ == "__main__":
    main()
