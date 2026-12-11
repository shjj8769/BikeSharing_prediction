# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""저장한 모델(../model.joblib)로 노트북의 2026 테스트를 다시 해서, 노트북에 저장된 결과와 같은지 확인합니다.

  평일: 셀 15~18 (2026-11-26 21시 ~ 12-03 20시, 1~36시간 뒤)  ← 셀 17 한 시점 표, 셀 18 MAE 표
  주말: 셀 31~32 (11/28·29, 12/05·06, k = 1,2,3,4,5,6,9,12,18,24,36,48)  ← 셀 32 MAE 표

노트북 셀 16은 2023~24로 학습한 셀 9의 섞는 비율(셀 13 표)을 썼으므로, 비교할 때도 그 비율을 씁니다 (--비율 노트북, 기본).
저장한 비율(2023~25로 다시 구한 것)로 같은 기간을 채점하려면: python 검증.py --비율 저장
날씨는 노트북처럼 Open-Meteo 아카이브에서 받습니다.
"""

import json
import re
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import joblib                                                     # noqa: E402
import numpy as np                                                # noqa: E402
import pandas as pd                                               # noqa: E402

NOTE = Path(__file__).resolve().parent
sys.path.insert(0, str(NOTE))
import 날씨                                                        # noqa: E402
import 모델 as M                                                   # noqa: E402
import 예측                                                        # noqa: E402

DATA = NOTE.parents[2] / "Data" / "5096"
MODEL_FILE = NOTE.parent / "model.joblib"
pd.set_option("display.width", 200)


def 노트북_출력():
    nb = json.load(open(NOTE / "따릉이_통일feature.ipynb", encoding="utf-8"))
    out = {}
    for c in nb["cells"]:
        if c["cell_type"] != "code":
            continue
        src = "".join(c["source"])
        text = "\n".join("".join(o.get("text", [])) or "".join(o.get("data", {}).get("text/plain", [])) for o in c.get("outputs", []))
        for 머리 in ("# 3) 학습된 섞는 비율", "# ===== 7일치 테스트 ③", "# ===== 7일치 테스트 ④", "# ===== 주말 test ②"):
            if src.startswith(머리):
                out[머리] = text
    return out


def 노트북_비율(text):
    """셀 13 출력의 섞는 비율 표 (노트북 셀 16이 쓴 값, 소수 둘째 자리)"""
    w = {}
    for seg, k, *v in re.findall(r"^(새벽|활동|저녁)\s+(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$", text, re.M):
        w[(seg, int(k))] = np.array(v, dtype=float)
    assert len(w) == 36, f"노트북 비율 표를 못 읽음 ({len(w)}개)"
    return w


def 수량(path):
    s = pd.read_csv(path)
    s = s[s["대여소번호"] == 5096]
    s.index = pd.to_datetime(s["일시"].str[:19])
    return s["대여가능수량"].astype(float)


def 평일_검증(bundle, 비율, 기대):
    # 셀 15: 7일치 수량 + 그 7일 전부터의 날씨
    s7 = 수량(DATA / "7일치 대여가능수량.csv").sort_index()
    w = 날씨.지난날씨((s7.index.min() - pd.Timedelta(days=7)).strftime("%Y-%m-%d"), s7.index.max().strftime("%Y-%m-%d"))
    표 = 예측.표_만들기(bundle, s7, w, s7.index.max())
    # 셀 16: 1~36시간 뒤
    ks = sorted({k for _, k in bundle["구간모델"]} & set(range(1, 37)))
    r = pd.concat([예측.k_예측(bundle, 표, k, 예측용=False, 비율=비율) for k in ks], ignore_index=True)
    r = r[r["종류"] == "평일"].copy()
    r["예측시점"] = r["시각"] - pd.to_timedelta(r["몇시간뒤"], unit="h")
    r["실제수량"] = s7.reindex(r["시각"]).values
    r["예측대수"] = np.rint(r["예측값"]).astype(int)
    r["절대오차"] = (r["실제수량"] - r["예측대수"]).abs()

    # 셀 17: 2026-12-01 08:00 한 시점
    one = r[r["예측시점"] == "2026-12-01 08:00"].sort_values("몇시간뒤")
    기대17 = [int(x) for x in re.findall(r"^\d+\s+\S+ \S+\s+\d+\s+\S+\s+(\d+)\s", 기대["# ===== 7일치 테스트 ③"], re.M)]
    print(f"[평일 셀 17] 2026-12-01 08:00 기준 1~36시간 뒤 예측대수 {len(one)}개, 노트북 {len(기대17)}개")
    print("  저장 모델:", one["예측대수"].tolist())
    기대17 = [기대17[k - 1] for k in one["몇시간뒤"]]
    print("  노트북   :", 기대17)
    same17 = one["예측대수"].tolist() == 기대17

    # 셀 18: 몇 시간 뒤 × 구간 MAE
    rows, 기대18 = {}, {}
    for line in 기대["# ===== 7일치 테스트 ④"].splitlines():
        m = re.match(r"^(\S+h)\s+" + r"\s+".join([r"([\d.]+)"] * 8) + r"\s*$", line)
        if m:
            기대18[m.group(1)] = [float(m.group(i)) for i in (2, 4, 6, 8)]
    groups = {f"{k}h": [k] for k in [1, 2, 3, 4, 5, 6, 9, 12, 18, 24, 36]}
    groups.update({"1~6h": range(1, 7), "7~24h": range(7, 25), "25~36h": range(25, 37)})
    차이 = 0
    for name, ks in groups.items():
        g = r[r["몇시간뒤"].isin(ks)]
        mae = [round(g[g["구간"] == s]["절대오차"].mean(), 2) for s in M.SEGMENTS] + [round(g["절대오차"].mean(), 2)]
        rows[name] = mae + 기대18.get(name, [np.nan] * 4)
        차이 = max(차이, np.nanmax(np.abs(np.array(mae) - np.array(기대18.get(name, [np.nan] * 4)))))
    표18 = pd.DataFrame(rows, index=[f"{s} 저장" for s in M.SEGMENTS + ["전체"]] + [f"{s} 노트북" for s in M.SEGMENTS + ["전체"]]).T
    print("[평일 셀 18] MAE(대)  저장 모델 vs 노트북")
    print(표18.to_string())
    print(f"  최대 차이 {차이:.2f}대,  셀 17 예측대수 {'같음' if same17 else '다름'}")
    return r


def 주말_검증(bundle, 기대):
    # 셀 22·31: 7일치 + 최근 7일 수량, 날씨
    s_new, s_old = 수량(DATA / "7stations_recent7days (3).csv"), 수량(DATA / "7일치 대여가능수량.csv")
    s8 = pd.concat([s_old, s_new]).groupby(level=0).last().sort_index()
    끝 = s_new.index.max()
    w = 날씨.지난날씨((s8.index.min() - pd.Timedelta(days=7)).strftime("%Y-%m-%d"), 끝.strftime("%Y-%m-%d"))
    표 = 예측.표_만들기(bundle, s8, w, 끝)
    # 셀 32
    r = pd.concat([예측.k_예측(bundle, 표, k, 예측용=False) for k in M.HOURS if k in bundle["주말모델"]], ignore_index=True)
    r = r[r["종류"] == "주말"].copy()
    r["실제수량"] = s8.reindex(r["시각"]).values
    r["예측대수"] = np.rint(r["예측값"]).astype(int)
    r["절대오차"] = (r["실제수량"] - r["예측대수"]).abs()
    기대32 = {m[0]: (float(m[1]), float(m[2])) for m in
              re.findall(r"^(\S+h)\s+([\d.]+)\s+([\d.]+)\s+[\d.]+\s+[\d.]+\s+[\d.]+\s*$", 기대["# ===== 주말 test ②"], re.M)}
    groups = {f"{k}h": [k] for k in M.HOURS}
    groups.update({"1~6h": range(1, 7), "9~24h": [9, 12, 18, 24], "36~48h": [36, 48]})
    rows, 차이 = {}, 0
    for name, ks in groups.items():
        g = r[r["몇시간뒤"].isin(ks)]
        n, mae = len(g), round(g["절대오차"].mean(), 2)
        e = 기대32.get(name, (np.nan, np.nan))
        rows[name] = {"시간 수": n, "MAE 저장": mae, "시간 수 노트북": e[0], "MAE 노트북": e[1]}
        차이 = max(차이, abs(mae - e[1]))
    print("[주말 셀 32] 저장 모델 vs 노트북")
    print(pd.DataFrame(rows).T.to_string())
    print(f"  최대 차이 {차이:.2f}대")
    return r


def main():
    if "--부분" in sys.argv:                                       # 학습 중간 확인: _학습중 폴더에 있는 k만 묶어서 검증
        import 학습
        ks = sorted(int(p.stem[1:]) for p in 학습.WORK.glob("k??.joblib"))
        bundle = 학습.묶기(ks)
        print("학습된 k만 검증:", ks)
    else:
        bundle = joblib.load(MODEL_FILE)
    기대 = 노트북_출력()
    비율 = bundle["비율"] if "--비율" in sys.argv and sys.argv[sys.argv.index("--비율") + 1] == "저장" else 노트북_비율(기대["# 3) 학습된 섞는 비율"])
    평일_검증(bundle, 비율, 기대)
    주말_검증(bundle, 기대)


if __name__ == "__main__":
    main()
