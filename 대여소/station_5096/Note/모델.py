# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 LG사이언스파크 E14동 모델 계산식. 노트북(따릉이_통일feature.ipynb)의 식을 그대로 옮겼습니다.

노트북과 결과가 같도록 함수 본문은 노트북 셀의 식 그대로이고, 바꾼 점은 아래 세 가지뿐입니다.
  - make_features 가 전역 df·weekday 대신 인자로 받음 (노트북에서 바꿔 끼우던 부분)
  - parts(학습 + 예측 한 번에)를 부품_학습 / 부품_예측 으로 나눔 → 학습한 모델을 저장할 수 있음
  - make_features(..., 예측용=True) 이면 실제 수량이 아직 없는 미래 시각도 남김

노트북 셀 번호
  - [기본] 컬럼 21개: 셀 3,  ①② 모델: 셀 5·15,  ③④⑤ feature·모델: 셀 7·9·16
  - 주말: [기본] 17개와 ①②는 셀 26·31,  통합 LGBM1은 셀 27·32
"""

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier, LGBMRegressor
from scipy.optimize import nnls
from sklearn.ensemble import (ExtraTreesRegressor, GradientBoostingRegressor, HistGradientBoostingRegressor,
                              RandomForestRegressor, VotingRegressor)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, cross_val_predict
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor

STATION = 5096
SEGMENTS = ["새벽", "활동", "저녁"]
HOURS = [1, 2, 3, 4, 5, 6, 9, 12, 18, 24, 36, 48]          # 섞는 비율을 학습하는 k (노트북과 같음)
K_ALL = list(range(1, 49))                                 # 예측하는 k (앱은 1~48시간 전부 필요)
K_TRAIN = HOURS                                            # 모델을 학습하는 k. 나머지 k는 가장 가까운 k의 모델을 씀 (가까운_k)
                                                           # 1~48 전부 학습하려면: python 학습.py 전부
WEATHER = ["기온", "체감온도", "시간강수량(mm)", "적설깊이(cm)", "풍속(m/s)", "상대습도(%)"]
PARTS = ["③ 오차AI", "LGBM1", "LGBM2", "Ridge"]

# ── feature 목록 (셀 3·7·26·27) ─────────────────────────────
BASE = ["시간_sin", "시간_cos", "1분기", "2분기", "3분기", "4분기", "요일_월", "요일_화", "요일_수", "요일_목", "요일_금",
        "기온", "체감온도", "시간강수량(mm)", "적설깊이(cm)", "풍속(m/s)", "상대습도(%)",
        "출근전_강수", "출근길_강수", "퇴근전_강수", "퇴근길_강수"]
INPUT = BASE + ["예측_대여", "예측_반납", "ŷ", "지금_수량", "변화1", "변화3", "지금_오차", "최근24_오차", "최근7일_오차",
                "어제_오차", "어제_수량", "합_대여", "합_반납"]                                   # ③ [입력] 34개
DROP_FEATURES = INPUT + ["최근7일_빠짐", "빠진뒤_시간", "같은시간_빠짐"]                           # ④
F13 = INPUT + ["빠질확률", "빠질대수", "지금_6", "지금_12", "수량_7일전", "오차_7일전", "변화_어제", "최대24", "최소24",
               "평균7일", "지금_쉬는날", "전날_쉬는날", "다음날_쉬는날", "비_사이", "시", "k"]     # ⑤
BASE_W = ["시간_sin", "시간_cos", "1분기", "2분기", "3분기", "4분기", "요일_토", "요일_일", "공휴일",
          "기온", "체감온도", "시간강수량(mm)", "적설깊이(cm)", "풍속(m/s)", "상대습도(%)", "오전_강수", "오후_강수"]
INPUT_W = BASE_W + ["예측_대여", "예측_반납", "ŷ", "지금_수량", "변화1", "변화3", "지금_오차", "최근24_오차", "최근7일_오차",
                    "어제_오차", "어제_수량", "합_대여", "합_반납"]                                  # ③ [입력] 30개
F13_W = INPUT_W + ["지금_6", "지금_12", "수량_7일전", "오차_7일전", "변화_어제", "최대24", "최소24", "평균7일",
                   "지금_쉬는날", "전날_쉬는날", "다음날_쉬는날", "비_사이", "시", "k"]                # ⑤ 44개 (빠짐 AI 없음)

# 공휴일 (셀 26, 2026년까지). 2027년부터는 holidays 패키지로 판정 → 공휴일_목록()
HOLIDAYS = set(pd.to_datetime("""
2023-08-15 2023-09-28 2023-09-29 2023-10-02 2023-10-03 2023-10-09 2023-12-25
2024-01-01 2024-02-09 2024-02-12 2024-03-01 2024-04-10 2024-05-06 2024-05-15 2024-06-06 2024-08-15
2024-09-16 2024-09-17 2024-09-18 2024-10-01 2024-10-03 2024-10-09 2024-12-25
2025-01-01 2025-01-27 2025-01-28 2025-01-29 2025-01-30 2025-03-03 2025-05-05 2025-05-06 2025-06-03
2025-06-06 2025-08-15 2025-10-03 2025-10-06 2025-10-07 2025-10-08 2025-10-09 2025-12-25
2026-01-01 2026-02-16 2026-02-17 2026-02-18 2026-03-02 2026-05-05 2026-05-25 2026-06-03 2026-08-17
2026-09-24 2026-09-25 2026-10-05 2026-10-09 2026-12-25""".split()))
HOLIDAYS_LAST_YEAR = 2026


# ── 모델 (셀 5·9 그대로) ─────────────────────────────────────
def lgbm(objective="regression", leaves=15):
    return LGBMRegressor(objective=objective, n_estimators=600, learning_rate=0.03, num_leaves=leaves, min_child_samples=30,
                         subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=42, verbose=-1)


def voting():
    return VotingRegressor([
        ("rf", RandomForestRegressor(300, min_samples_leaf=3, n_jobs=-1, random_state=42)),
        ("et", ExtraTreesRegressor(300, min_samples_leaf=3, n_jobs=-1, random_state=42)),
        ("gb", GradientBoostingRegressor(n_estimators=300, max_depth=4, learning_rate=0.05, random_state=42)),
        ("hgb", HistGradientBoostingRegressor(max_iter=400, learning_rate=0.05, random_state=42)),
        ("xgb", XGBRegressor(n_estimators=500, max_depth=5, learning_rate=0.05, subsample=0.8, colsample_bytree=0.8, random_state=42)),
        ("lgbm", lgbm()),
        ("mlp", make_pipeline(StandardScaler(), MLPRegressor(hidden_layer_sizes=(64, 32), max_iter=800, early_stopping=True, random_state=42)))])


def small_lgbm():
    return LGBMRegressor(objective="regression_l1", n_estimators=600, learning_rate=0.03, num_leaves=7, min_child_samples=50,
                         subsample=0.6, subsample_freq=1, colsample_bytree=0.55, random_state=42, verbose=-1)


def drop_clf():
    return LGBMClassifier(n_estimators=400, learning_rate=0.03, num_leaves=7, min_child_samples=50, subsample=0.7,
                          subsample_freq=1, colsample_bytree=0.6, random_state=42, verbose=-1)


def ridge():
    return make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=1.0))


# ── 날짜 판정 ────────────────────────────────────────────────
def 공휴일_목록(years):
    """노트북 HOLIDAYS(2026년까지) + 2027년부터는 holidays 패키지(대체공휴일 포함).
    노트북 목록은 평일에 걸린 공휴일만 있으므로(예: 일요일인 2026-03-01은 없음) 패키지에서도 평일만 씀.
    패키지 0.110은 2026년에 05-01(노동절)·07-17(제헌절)도 공휴일로 보지만, 2026년까지는 노트북 목록을 그대로 따름."""
    days = {d for d in HOLIDAYS if d.year in years}
    later = [y for y in years if y > HOLIDAYS_LAST_YEAR]
    if later:
        import holidays                                     # 2027년 이후를 예측할 때만 필요
        days |= {pd.Timestamp(d) for d in holidays.KR(years=later) if pd.Timestamp(d).dayofweek < 5}
    return days


def 공휴일인가(dates):
    dates = pd.DatetimeIndex(dates).normalize()
    return dates.isin(list(공휴일_목록(set(dates.year))))


def 쉬는날인가(dates):
    """운영용 판정: 토·일 또는 공휴일 (노트북은 팀 CSV에 없는 날을 썼지만 미래 날짜에는 쓸 수 없음)"""
    dates = pd.DatetimeIndex(dates)
    return (dates.dayofweek >= 5) | 공휴일인가(dates)


def 구간(index):
    h = pd.DatetimeIndex(index).hour
    return np.select([h < 8, h < 20], ["새벽", "활동"], "저녁")


# ── [기본] 컬럼 (셀 3·15, 주말은 셀 26·31) ──────────────────
def add_base_columns(df):
    h = df.index.hour
    df["시"] = h
    df["시간_sin"], df["시간_cos"] = np.sin(2 * np.pi * h / 24), np.cos(2 * np.pi * h / 24)
    for q in range(1, 5):
        df[f"{q}분기"] = (df.index.quarter == q).astype(int)
    for i, name in enumerate("월화수목금"):
        df[f"요일_{name}"] = (df.index.dayofweek == i).astype(int)
    day, rain = df.index.normalize(), df["시간강수량(mm)"]
    for name, (a, b) in {"출근전_강수": (3, 6), "출근길_강수": (7, 9), "퇴근전_강수": (13, 16), "퇴근길_강수": (17, 19)}.items():
        df[name] = rain.where((h >= a) & (h <= b), 0).groupby(day).transform("sum")
    return df


def add_weekend_columns(df):
    dn, hh = df.index.normalize(), df.index.hour
    is_hol = 공휴일인가(dn)
    df["요일_토"], df["요일_일"], df["공휴일"] = (df.index.dayofweek == 5).astype(int), (df.index.dayofweek == 6).astype(int), is_hol.astype(int)
    for name, (a, b) in {"오전_강수": (9, 12), "오후_강수": (13, 18)}.items():
        df[name] = df["시간강수량(mm)"].where((hh >= a) & (hh <= b), 0).groupby(dn).transform("sum")
    return df


# ── ①② 저장 모델로 예측 (셀 15·31: 열마다 예측하고 0 아래는 자름) ──
def 입력모델_예측(df, rows, models, base):
    for col, features in [("예측_대여", base), ("예측_반납", base), ("ŷ", base + ["예측_대여", "예측_반납"])]:
        if rows.any():
            df.loc[rows, col] = np.clip(models[col].predict(df.loc[rows, features]), 0, None)


def 입력모델_학습(df, fit, base, targets=("대여수", "반납수", "y")):
    """셀 15·31: fit 행으로 ①② 학습. fit 행의 값은 월 단위 교차예측(GroupKFold 5), 모델은 fit 전체로 학습해서 돌려줌"""
    month = df.index.strftime("%Y-%m")
    models = {}
    for col, target, make, features in [("예측_대여", targets[0], lambda: lgbm("poisson"), base),
                                        ("예측_반납", targets[1], lambda: lgbm("poisson"), base),
                                        ("ŷ", targets[2], voting, base + ["예측_대여", "예측_반납"])]:
        oof = cross_val_predict(make(), df.loc[fit, features], df.loc[fit, target], groups=month[fit], cv=GroupKFold(5))
        models[col] = make().fit(df.loc[fit, features], df.loc[fit, target])
        df.loc[fit, col] = np.clip(oof, 0, None)
    return models


# ── ③④⑤ feature (셀 7 그대로. 전역 df·weekday → 인자) ──────
def make_features(df, weekday, k, 예측용=False):
    z = df.copy()
    b = z["y"].ffill(limit=3)                 # 실시간 수량 (1~3시간 빠지면 직전 값)
    e = z["오차"]                              # y - ŷ
    days = 24 * int(np.ceil(k / 24))          # '어제' = k에 맞춰 며칠 전
    # ③ [입력]
    z["지금_수량"] = b.shift(k)
    z["변화1"], z["변화3"] = b.diff(1).shift(k), b.diff(3).shift(k)
    z["지금_오차"] = e.shift(k)
    z["최근24_오차"] = e.rolling(24, min_periods=1).mean().shift(k)
    z["최근7일_오차"] = e.rolling(168, min_periods=1).mean().shift(k)
    z["어제_오차"], z["어제_수량"] = e.shift(days), b.shift(days)
    z["합_대여"] = z["예측_대여"].rolling(k, min_periods=1).sum()   # 지금 ~ 맞힐 시각 예측 대여 합
    z["합_반납"] = z["예측_반납"].rolling(k, min_periods=1).sum()
    # ④ 빠짐: 1시간에 25대 이상 줄어든 적
    drop = (b.diff(1) <= -25).astype(float)
    z["빠짐"] = drop.rolling(min(k, 12)).max()                       # target: 맞힐 시각까지(최대 12시간) 빠짐 여부
    z["최근7일_빠짐"] = drop.rolling(168, min_periods=1).sum().shift(k)
    pos = pd.Series(np.arange(len(z)), index=z.index)
    z["빠진뒤_시간"] = (pos - pos.where(drop > 0).ffill()).shift(k)
    z["같은시간_빠짐"] = pd.concat([z["빠짐"].shift(24 * d) for d in range(int(np.ceil(k / 24)), 8)], axis=1).mean(axis=1)
    # ⑤ 13번 추가 14개
    z["지금_6"], z["지금_12"] = b.shift(k + 6), b.shift(k + 12)
    z["수량_7일전"], z["오차_7일전"] = b.shift(168), e.shift(168)
    z["변화_어제"] = b.shift(days) - b.shift(days + k)
    z["최대24"] = b.rolling(24, min_periods=1).max().shift(k)
    z["최소24"] = b.rolling(24, min_periods=1).min().shift(k)
    z["평균7일"] = b.rolling(168, min_periods=1).mean().shift(k)
    off = z["쉬는날"].groupby(z.index.normalize()).first()
    dates = z.index.normalize()
    z["지금_쉬는날"] = z["쉬는날"].shift(k)
    z["전날_쉬는날"] = off.reindex(dates - pd.Timedelta(days=1)).fillna(0).values
    z["다음날_쉬는날"] = off.reindex(dates + pd.Timedelta(days=1)).fillna(0).values
    z["비_사이"] = z["시간강수량(mm)"].rolling(k, min_periods=1).sum()
    z["k"] = k
    keep = weekday & z["지금_수량"].notna() & z["ŷ"].notna()
    if not 예측용:                                                    # 학습·채점: 정답(y)이 있는 행만
        keep &= z["y"].notna()
    return z[keep]


# ── ④ 빠짐 AI (셀 16) ───────────────────────────────────────
def 빠짐AI_학습(train):
    """train의 빠질확률(월 단위 교차예측)과 train 전체로 학습한 분류 모델. 빠짐이 20건 미만인 구간은 (0, None)"""
    if train["빠짐"].fillna(0).sum() < 20:
        return 0.0, None
    groups = train.index.strftime("%Y-%m")
    oof = cross_val_predict(drop_clf(), train[DROP_FEATURES], train["빠짐"].fillna(0),
                            groups=groups, cv=GroupKFold(5), method="predict_proba")[:, 1]
    return oof, drop_clf().fit(train[DROP_FEATURES], train["빠짐"].fillna(0))


def 빠짐AI_예측(clf, test):
    return 0.0 if clf is None else clf.predict_proba(test[DROP_FEATURES])[:, 1]


# ── ③⑤ 부품 4개 (셀 9의 ridge_by_hour·parts를 학습/예측으로 나눔) ──
def _시간대별_학습(train, target, features):
    out = {}
    for hh in sorted(train["시"].unique()):
        tr_h = train[train["시"] == hh]
        out[int(hh)] = ridge().fit(tr_h[features], target[tr_h.index])
    return out


def _시간대별_예측(models, test, features):
    out = pd.Series(np.nan, index=test.index)
    for hh in test["시"].unique():
        te_h = test["시"] == hh
        out[te_h] = models[int(hh)].predict(test.loc[te_h, features])
    return out


def 부품_학습(train, k):
    return {"③ 오차AI": _시간대별_학습(train, train["y"] - train["ŷ"], INPUT),
            "LGBM1": small_lgbm().fit(train[F13], train["y"] - train["지금_수량"]),
            "LGBM2": small_lgbm().fit(train[F13], train["y"] - train["ŷ"]),
            "Ridge": _시간대별_학습(train, train["y"] - train["지금_수량"] if k <= 6 else train["y"], F13)}


def 부품_예측(m, test, k):
    err_ai = test["ŷ"] + _시간대별_예측(m["③ 오차AI"], test, INPUT)
    lgbm1 = test["지금_수량"] + m["LGBM1"].predict(test[F13])
    lgbm2 = test["ŷ"] + m["LGBM2"].predict(test[F13])
    rg = _시간대별_예측(m["Ridge"], test, F13)
    if k <= 6:
        rg = test["지금_수량"] + rg
    return pd.DataFrame({"③ 오차AI": err_ai, "LGBM1": lgbm1, "LGBM2": lgbm2, "Ridge": rg})


def 섞는비율_학습(train, k):
    """셀 9: train 안에서 월 단위 교차예측 → 실제와 가장 가깝게 섞는 비율 (음수 없음, 합 1). 노트북 표처럼 소수 둘째 자리"""
    groups = train.index.strftime("%Y-%m")
    oof = pd.concat([부품_예측(부품_학습(train.iloc[a], k), train.iloc[b], k)
                     for a, b in GroupKFold(5).split(train, groups=groups)]).reindex(train.index)
    ok = oof.notna().all(axis=1)
    w, _ = nnls(oof[ok].values, train.loc[ok, "y"].values)
    return (w / w.sum()).round(2)


def 가까운_k(ks, k):
    """ks 중 k와 가장 가까운 값 (같으면 작은 쪽, 셀 16 blend_weights와 같은 규칙)"""
    return min(sorted(ks), key=lambda kk: abs(kk - k))


def 가까운_비율(weights, seg, k):
    """셀 16 blend_weights: 비율을 학습한 k 중 가장 가까운 k"""
    return np.asarray(weights[(seg, 가까운_k([kk for s, kk in weights if s == seg], k))], dtype=float)


# ── 주말 통합 LGBM1 (셀 27 weekend_lgbm1) ────────────────────
def 주말_학습(train):
    return small_lgbm().fit(train[F13_W], train["y"] - train["지금_수량"])


def 주말_예측(model, test):
    return (test["지금_수량"] + model.predict(test[F13_W])).clip(lower=0)
