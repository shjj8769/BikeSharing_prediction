# 작성일 2026 - 12 - 10
# 작성자 - 신현진
"""서울시 공공자전거 대여이력(2023~2025, 월별 CSV)에서 2733(마곡13단지 정문 앞, ST-2050)의 대여·반납 기록을 골라 저장.
  대여: 2733에서 빌린 기록 전부 (도착지 상관없음)
  반납: 2733에 반납한 기록 전부 (출발지 상관없음)
원본 대여이력 폴더는 Data/2728/ 에 있음 (용량이 커서 한 곳에만 둠)
사용: python 대여이력_거르기.py
결과: Data/2733/대여소_2733_마곡13단지_정문_앞.csv, Data/2733/반납_2733_마곡13단지_정문_앞.csv
      (열은 2728의 대여소_2728_마곡나루역_3번출구.csv / 반납_2728_마곡나루역_3번출구.csv 와 같음)"""
import csv, time
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / "Data"
원본폴더들 = sorted((DATA / "2728").glob("서울특별시 공공자전거 대여이력 정보_20*"))
번호, 아이디 = 2733, "ST-2050"
대여파일 = DATA / "2733" / "대여소_2733_마곡13단지_정문_앞.csv"
반납파일 = DATA / "2733" / "반납_2733_마곡13단지_정문_앞.csv"
csv.field_size_limit(10_000_000)


def 열기(f):
    for enc in ("utf-8-sig", "cp949"):
        try:
            with open(f, encoding=enc) as h: h.readline()
            return open(f, encoding=enc, newline="")
        except UnicodeDecodeError:
            continue
    raise ValueError(f"인코딩 모름: {f}")


def 맞음(row, i, j):
    """i = 대여소번호 칸, j = 대여소ID 칸"""
    v = row[i].strip() if len(row) > i else ""
    return (v.isdigit() and int(v) == 번호) or (j is not None and len(row) > j and row[j] == 아이디)


머리 = None; 대여, 반납 = [], []; 시작 = time.time()
for 폴더 in 원본폴더들:
    for f in sorted(폴더.glob("*.csv")):
        a0, b0 = len(대여), len(반납)
        with 열기(f) as h:
            r = csv.reader(h); 첫줄 = next(r)
            if 머리 is None: 머리 = 첫줄
            ri, rj = 첫줄.index("대여 대여소번호"), (첫줄.index("대여대여소ID") if "대여대여소ID" in 첫줄 else None)
            bi, bj = 첫줄.index("반납대여소번호"), (첫줄.index("반납대여소ID") if "반납대여소ID" in 첫줄 else None)
            for row in r:
                if 맞음(row, ri, rj): 대여.append(row)
                if 맞음(row, bi, bj): 반납.append(row)
        print(f"{f.name}: 대여 {len(대여) - a0}건, 반납 {len(반납) - b0}건  ({time.time() - 시작:.0f}초)", flush=True)

for 파일, 줄들 in ((대여파일, 대여), (반납파일, 반납)):
    파일.parent.mkdir(parents=True, exist_ok=True)
    with open(파일, "w", encoding="utf-8-sig", newline="") as h:
        w = csv.writer(h); w.writerow(머리); w.writerows(줄들)
    print(f"저장: {파일.name} ({len(줄들):,}건)")
