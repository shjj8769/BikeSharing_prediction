# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 시간별 수량 모으기 → ../../../Data/5096/5096_수량.csv (+ 통합 DB 수량기록)

2728의 수량_API.py(서울 열린데이터광장 따릉이 API) 함수를 그대로 불러 씁니다. 2728 파일은 바꾸지 않습니다.
  ① 최근 7일 중 5096 수량이 없는 시간 → bikeListHist 로 채움 (서버가 꺼져 있던 동안)
  ② 지금 시각 → bikeListHist, 아직 없으면 실시간 bikeList
인증키: 대여소/.env 의 SEOUL_API_KEY

실행 (Note 폴더에서): python 수량.py
"""

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]                       # 대여소/
sys.path.insert(0, str(ROOT))
from station_2728.Note import 수량_API as API                    # noqa: E402  (읽기만, 2728 코드 그대로)
from station_5096 import data                                    # noqa: E402


def _5096만(rows, 시각):
    d = API.표로(rows, 시각)
    return d[d["대여소번호"] == data.STATION]


def 모으기():
    """빠진 시간을 채우고 지금 수량을 받아 저장. 지금(정시, 한국 시각, 시간대 없음)을 돌려줌"""
    키 = API.키읽기()
    if not 키:
        raise SystemExit("대여소/.env 에 SEOUL_API_KEY= 서울 열린데이터광장 인증키를 넣어 주세요.")
    지금 = pd.Timestamp.now(tz="Asia/Seoul").floor("h")

    있음 = set(data.read_counts()["시각"])
    빠진 = [t for t in pd.date_range(지금 - pd.Timedelta(hours=167), 지금 - pd.Timedelta(hours=1), freq="h")
            if t.tz_localize(None) not in 있음]
    새것, 못받음 = [], []
    for t in 빠진:
        try:
            d = _5096만(API.받기(키, t), t)
        except Exception as e:                                         # 한 시간 실패해도 나머지는 계속
            print(f"[수량] {t:%m-%d %H시} 실패: {e}", flush=True)
            d = pd.DataFrame()
        (새것.append(d) if len(d) else 못받음.append(t))
    if 빠진:
        print(f"[수량] 빠진 시간 {len(빠진)}개 중 {len(빠진) - len(못받음)}개 채움" + (f" (못 받음 {len(못받음)}개)" if 못받음 else ""), flush=True)

    d = _5096만(API.받기(키, 지금), 지금)
    if d.empty:
        d = _5096만(API.받기(키), 지금)
    if d.empty:
        raise RuntimeError(f"{지금:%Y-%m-%d %H:%M} 5096 수량을 받지 못했습니다.")
    새것.append(d)

    새 = pd.concat(새것, ignore_index=True)
    옛 = pd.read_csv(data.COUNT_FILE, encoding="utf-8-sig") if data.COUNT_FILE.exists() else pd.DataFrame(columns=API.열순서)
    합 = pd.concat([옛, 새], ignore_index=True).drop_duplicates(["대여소번호", "일시"], keep="last").sort_values("일시")
    data.write_csv(합, data.COUNT_FILE)
    print(f"[수량] {지금:%Y-%m-%d %H:%M}  5096 {int(d['대여가능수량'].iloc[0])}대 → {data.COUNT_FILE.name} {len(합)}줄", flush=True)
    DB저장(새)
    return 지금.tz_localize(None)


def DB저장(새):
    """통합 DB(대여소/db.py) 수량기록에도 저장. DB가 안 되면 알리기만 하고 CSV 흐름은 그대로"""
    try:
        import db
        db.준비()
        q = 새.assign(시각=pd.to_datetime(새["일시"].astype(str).str[:19]))
        print(f"[DB] 수량 {db.수량_저장(q)}줄 저장", flush=True)
    except Exception as e:
        print(f"[DB] 수량 저장 못 함 (CSV는 저장됨): {type(e).__name__} {e}", flush=True)


if __name__ == "__main__":
    모으기()
