# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""저장한 5096 모델(../model.joblib)로 예측하는 부분. 예측_만들기.py(운영)와 검증.py(노트북과 비교)가 같이 씁니다.

표_만들기  : 2026 수량 + 날씨 → 노트북 셀 15(평일 표)·31(주말 표)과 같은 모양의 표 2개
            ①② 값은 저장한 모델로 다시 계산 (평일 행 = 평일 모델, 쉬는 날 행 = 주말 모델)
k_예측     : k시간 뒤 예측. 맞힐 시각이 평일이면 그 구간 모델, 토·일·공휴일이면 주말 통합 모델
"""

import numpy as np
import pandas as pd

import 모델 as M


def 표_만들기(bundle, 수량, 날씨, 끝):
    """수량: 실제 수량 Series (시간별, 빈 시간 없이). 날씨: 시간별 날씨 6개 DataFrame. 끝: 표의 마지막 시각 (지금 + 48시간)"""
    이전 = bundle["이전수량"]
    idx = pd.date_range(이전.index.min(), 끝, freq="h")
    df = pd.DataFrame(index=idx)
    df["y"] = 이전.reindex(idx)
    df.loc[수량.index, "y"] = 수량.to_numpy(float)
    날씨 = 날씨.reindex(idx)
    for c in M.WEATHER:
        df[c] = 날씨[c].astype(float)
    M.add_base_columns(df)
    off = M.쉬는날인가(idx)
    known = idx >= 수량.index.min()                       # 노트북의 2026 test·past 행처럼 수량 기록이 시작된 뒤부터
    df["쉬는날"] = off.astype(int)
    df["구간"] = np.where(known, M.구간(idx), None)
    weekday = pd.Series(~off & known, index=idx)
    weekend = pd.Series(off & known, index=idx)
    df[["예측_대여", "예측_반납", "ŷ"]] = np.nan
    날씨있음 = df[M.WEATHER].notna().all(axis=1)
    M.입력모델_예측(df, weekday & 날씨있음, bundle["평일입력"], M.BASE)        # 셀 15: 평일 표는 평일 행만 값이 있음
    df["오차"] = df["y"] - df["ŷ"]
    dfw = M.add_weekend_columns(df.copy())
    M.입력모델_예측(dfw, weekend & 날씨있음, bundle["주말입력"], M.BASE_W)      # 셀 31: 평일 행은 평일 값 그대로
    dfw["오차"] = dfw["y"] - dfw["ŷ"]
    return df, weekday, dfw, weekend


def k_예측(bundle, 표, k, 시각들=None, 예측용=True, 비율=None):
    """k시간 뒤 예측. 시각들(맞힐 시각)이 없으면 만들 수 있는 모든 시각. 비율: 섞는 비율 표 (없으면 저장한 것)"""
    df, weekday, dfw, weekend = 표
    비율 = bundle["비율"] if 비율 is None else 비율
    out = []
    z = M.make_features(df, weekday, k, 예측용)
    if 시각들 is not None:
        z = z[z.index.isin(시각들)]
    for seg in M.SEGMENTS:
        x = z[z["구간"] == seg].copy()
        if len(x) == 0:
            continue
        km = M.가까운_k([kk for s, kk in bundle["구간모델"] if s == seg], k)   # 전용 모델이 없는 k는 가장 가까운 k의 모델
        m = bundle["구간모델"][(seg, km)]
        x["빠질확률"] = M.빠짐AI_예측(m["빠짐AI"], x)
        x["빠질대수"] = x["빠질확률"] * x["지금_수량"]
        p = (M.부품_예측(m["부품"], x, km).values @ M.가까운_비율(비율, seg, k)).clip(0)
        out.append(pd.DataFrame({"시각": x.index, "몇시간뒤": k, "종류": "평일", "구간": seg, "모델": f"평일 {seg} {km}시간 뒤",
                                 "지금_수량": x["지금_수량"].values, "예측값": p}))
    zw = M.make_features(dfw, weekend, k, 예측용)
    if 시각들 is not None:
        zw = zw[zw.index.isin(시각들)]
    if len(zw):
        km = M.가까운_k(bundle["주말모델"], k)
        out.append(pd.DataFrame({"시각": zw.index, "몇시간뒤": k, "종류": "주말", "구간": M.구간(zw.index),
                                 "모델": f"주말·공휴일 통합 {km}시간 뒤", "지금_수량": zw["지금_수량"].values,
                                 "예측값": M.주말_예측(bundle["주말모델"][km], zw).values}))
    if not out:
        return pd.DataFrame(columns=["시각", "몇시간뒤", "종류", "구간", "모델", "지금_수량", "예측값"])
    return pd.concat(out, ignore_index=True)


def 앞으로_48시간(bundle, 표, 지금):
    """지금(정시) 기준 1~48시간 뒤 예측 48행"""
    지금 = pd.Timestamp(지금)
    rows = []
    for k in M.K_ALL:
        t = 지금 + pd.Timedelta(hours=k)
        r = k_예측(bundle, 표, k, 시각들=[t])
        if len(r) != 1:
            raise ValueError(f"{t} ({k}시간 뒤) 예측을 만들 수 없습니다. 수량·날씨 입력을 확인하세요.")
        rows.append(r)
    out = pd.concat(rows, ignore_index=True)
    out.insert(0, "기준시각", 지금)
    out["예측대수"] = np.rint(out["예측값"]).astype(int)
    return out[["기준시각", "시각", "몇시간뒤", "종류", "구간", "모델", "예측대수", "예측값", "지금_수량"]]
