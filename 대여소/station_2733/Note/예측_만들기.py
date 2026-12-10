# 작성일 2026 - 12 - 10
# 작성자 - 신현진
# (2728 코드를 복사해 2733 마곡13단지 정문 앞용으로 바꿈)

"""저장된 2733 모델로 앞으로 48시간을 예측해 ../../../Data/2733/2733_2026_48시간예측.csv 로 저장합니다. (약 3분 20초)

노트북(따릉이_대여가능.ipynb)의 16번 첫 셀(test26)과 17번 둘째 셀(앱예측)을 그대로 불러 실행합니다.
모델 코드는 바꾸지 않습니다. 결과 파일은 노트북 16번 마지막 셀이 만드는 파일과 같은 형식입니다.

실행 (Note 폴더에서):
    python 예측_만들기.py                       지금 = 수량 파일의 2733 마지막 시각
    python 예측_만들기.py "2026-12-09 13:00"    지금을 직접 지정
필요한 것: ../../../Data/2733/2733_모델저장소.joblib, 최신 수량 파일, 48시간 뒤까지의 날씨 예보 (날씨_API.py)
"""

import json
import os
import sys
import tempfile
from pathlib import Path

NOTE = Path(__file__).resolve().parent
COUNT_FILES = ["../../../Data/2733/7stations_recent7days.csv", "../../../Data/2733/7stations_recent7days_2.csv",
               "../../../Data/2733/7stations_realtime.csv"]      # 실시간 수량 (수량_API.py)
OUT = "../../../Data/2733/2733_2026_48시간예측.csv"


def main():
    os.chdir(NOTE)                                    # 노트북 코드가 ../../../Data/2733/ (project/Data/2733) 경로로 파일을 읽음
    sys.path.insert(0, str(NOTE))                     # 모델저장소.py
    import pandas as pd

    q = pd.concat([pd.read_csv(f) for f in COUNT_FILES if Path(f).exists()])
    q = q[q["대여소번호"] == 2733]
    s = pd.Series(q["대여가능수량"].to_numpy(float), pd.to_datetime(q["일시"].str[:19]))
    # 수정일 2026 - 12 - 10 / 수정자 - 신현진 (통합 DB 수량기록의 실제 수량을 먼저 쓰고, DB에 없는 시각만 CSV로 채움)
    db = DB()
    if db:
        try:
            s = pd.concat([db.수량_읽기(2733), s])
        except Exception as e:
            print(f'[DB] 수량 읽기 못 함 → CSV만 사용: {type(e).__name__} {e}')
    s = s[~s.index.duplicated()].sort_index()
    지금 = pd.Timestamp(sys.argv[1]) if len(sys.argv) > 1 else s.index.max()

    # 수정일 2026 - 12 - 09 / 수정자 - 신현진 (빈 시간 보간)
    # 실시간 API는 지나간 시간 수량을 주지 않아서, 수집이 빠진 시간이 있으면 모델 입력에 빈 시각이 생겨 예측이 실패함.
    # → 처음 ~ 지금 사이 빠진 시간을 앞뒤 수량으로 선형 보간한 임시 파일을 만들어 넣음 (원본 csv는 그대로, 모델도 그대로)
    시간축 = pd.date_range(s.index.min(), 지금, freq="h")
    빠짐 = 시간축.difference(s.index)
    s = s.reindex(시간축).interpolate().round()
    if len(빠짐): print(f'빈 시간 {len(빠짐)}개 보간: {빠짐[0]} ~ {빠짐[-1]}')
    임시 = Path(tempfile.gettempdir()) / "2733_수량_보간.csv"
    pd.DataFrame({"대여소번호": 2733, "대여가능수량": s.to_numpy(), "일시": s.index.astype(str)}).to_csv(임시, index=False)

    셀들 = [''.join(c['source']) for c in json.load(open('따릉이_대여가능.ipynb', encoding='utf-8'))['cells'] if c['cell_type'] == 'code']
    g = {'__name__': 'nb'}
    exec(next(s for s in 셀들 if s.startswith('# 26년 test 준비')), g)       # test26, 쓸모델
    exec(next(s for s in 셀들 if s.startswith('# 앱에서 쓰는 방법')), g)      # 앱예측
    결과 = g['앱예측'](str(지금), [str(임시)])
    결과.to_csv(OUT, index=False, encoding='utf-8-sig')
    print(f'저장: {OUT} (기준 {지금}, {len(결과)}행)')
    # 수정일 2026 - 12 - 10 / 수정자 - 신현진 (48시간 예측 중 1~4시간 뒤만 DB 수량기록 예측_1h~4h에 저장. 앱은 48시간 CSV 그대로 사용)
    if db:
        try:
            print(f'[DB] 1~4시간 뒤 예측 {db.예측_저장(2733, 결과)}칸 저장')
        except Exception as e:
            print(f'[DB] 예측 저장 못 함 (CSV는 저장됨): {type(e).__name__} {e}')


def DB():
    """대여소/db.py 불러오기. 없거나 실패하면 None (CSV만으로 진행)"""
    try:
        sys.path.insert(0, str(NOTE.parents[1]))      # 대여소/
        import db
        return db
    except Exception as e:
        print(f'[DB] 연결 모듈 불러오기 실패 → CSV만 사용: {type(e).__name__} {e}')
        return None


if __name__ == '__main__':
    main()
