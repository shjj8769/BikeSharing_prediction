# 작성일 2026 - 12 - 09
# 작성자 - 신현진

"""2728 실시간 갱신: ① 따릉이 수량 → ② 기상청 날씨(관측·예보) → ③ 48시간 예측  을 차례로 실행합니다.

실행 (Note 폴더에서):
    python 갱신.py            한 번만 갱신
    python 갱신.py --반복      매시간 10분마다 계속 갱신 (끄려면 Ctrl+C)

결과는 project/Data/2728/ 에 저장되고, API(/2728/now, /history, /prediction)가 그 파일을 읽습니다.
한 번에 약 4~6분 (예측 3분 20초 + 날씨 예보 받기).
"""

import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

NOTE = Path(__file__).resolve().parent
sys.path.insert(0, str(NOTE))
import 날씨_API                                       # noqa: E402
import 수량_API                                       # noqa: E402

관측시작 = '2026-12-01 00:00'                        # 26년 test 시작(12-01 21시)보다 앞. 출퇴근 강수 합계를 위해 0시부터
예보발표시각 = (2, 5, 8, 11, 14, 17, 20, 23)           # 단기예보 발표 시각


def 최근발표(지금):
    """지금보다 1시간 이상 전에 나온 가장 최근 단기예보 발표 시각 (발표 직후에는 자료가 덜 올라와 있을 수 있음)"""
    t = 지금 - pd.Timedelta(hours=1)
    while t.hour not in 예보발표시각: t -= pd.Timedelta(hours=1)
    return t


def 한번():
    시작 = time.time()
    지금 = 수량_API.main()                                                     # ① 수량 (지금 = 정시)

    키 = 날씨_API.인증키읽기()                                                 # ② 날씨
    if not 키: raise SystemExit('대여소/.env 에 KMA_API_KEY 가 없습니다.')
    관측 = 날씨_API.관측받기(키, 시작=관측시작, 끝=str(지금))
    관측.to_csv(날씨_API.폴더 / '2728_test_날씨_관측.csv', encoding='utf-8-sig')
    눈 = 관측['적설깊이(cm)'].dropna()
    # 수정일 2026 - 12 - 10 / 수정자 - 신현진 (예보를 48시간 뒤가 속한 날 23시까지 받기)
    # 모델이 그날의 시간대 강수 합계(평일 퇴근길 17~19시, 주말 오후 13~18시 등)를 쓰므로,
    # 마지막 날의 뒷시간 예보가 없으면 그날 전체가 입력에서 빠져 예측이 실패함 (12-10 11시 기준 → 12-12 토요일)
    예보끝 = (지금 + pd.Timedelta(hours=48)).normalize() + pd.Timedelta(hours=23)
    예보 = 날씨_API.예보받기(키, 발표=str(최근발표(지금)), 처음=지금 + pd.Timedelta(hours=1),
                         끝=예보끝, 쌓인눈=눈.iloc[-1] if len(눈) else 0.0)
    예보.to_csv(날씨_API.폴더 / '2728_test_날씨_예보.csv', encoding='utf-8-sig')
    print(f'[날씨] 관측 ~{관측.index[-1]}, 예보 {예보.index[0]} ~ {예보.index[-1]} (빈칸 {int(예보.isna().sum().sum())})', flush=True)

    r = subprocess.run([sys.executable, str(NOTE / '예측_만들기.py'), str(지금)], cwd=NOTE)   # ③ 예측 (노트북 코드를 따로 실행)
    if r.returncode != 0: raise SystemExit('[예측] 실패')
    print(f'[완료] 기준 {지금}  {time.time() - 시작:.0f}초', flush=True)


def 반복():
    while True:
        try:
            한번()
        except (Exception, SystemExit) as e:                                   # 한 번 실패해도 다음 시간에 다시
            print(f'[실패] {e}', flush=True)
        다음 = (pd.Timestamp.now().floor('h') + pd.Timedelta(hours=1, minutes=10))
        print(f'다음 갱신: {다음:%H:%M}', flush=True)
        time.sleep(max(60, (다음 - pd.Timestamp.now()).total_seconds()))


if __name__ == '__main__':
    반복() if '--반복' in sys.argv else 한번()
