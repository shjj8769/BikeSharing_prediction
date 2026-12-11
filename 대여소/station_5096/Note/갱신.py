# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""5096 실시간 갱신: ① 따릉이 수량(수량.py) → ② 날씨 + 48시간 예측(예측_만들기.py) 을 차례로 실행합니다.

실행 (Note 폴더에서):
    python 갱신.py            한 번만 갱신
    python 갱신.py --반복      켜자마자 한 번, 그 뒤 매시 10분마다 (끄려면 Ctrl+C)

결과는 project/Data/5096/ 에 저장되고, API(/5096/now, /history, /prediction)가 그 파일을 읽습니다.
예측은 별도 프로세스로 실행합니다 (모델 파일을 매번 새로 읽고, 끝나면 메모리를 돌려줌).
"""

import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

NOTE = Path(__file__).resolve().parent
sys.path.insert(0, str(NOTE))
import 수량                                                        # noqa: E402


def 한번():
    시작 = time.time()
    지금 = 수량.모으기()                                                       # ① 수량 (지금 = 정시)
    r = subprocess.run([sys.executable, str(NOTE / "예측_만들기.py"), str(지금)], cwd=NOTE)   # ② 날씨 + 예측
    if r.returncode != 0:
        raise SystemExit("[예측] 실패")
    print(f"[5096 완료] 기준 {지금}  {time.time() - 시작:.0f}초", flush=True)


def 반복():
    while True:
        try:
            한번()
        except (Exception, SystemExit) as e:                                  # 한 번 실패해도 다음 시간에 다시
            print(f"[5096 실패] {e}", flush=True)
        다음 = pd.Timestamp.now().floor("h") + pd.Timedelta(hours=1, minutes=10)
        print(f"[5096] 다음 갱신: {다음:%H:%M}", flush=True)
        time.sleep(max(60, (다음 - pd.Timestamp.now()).total_seconds()))


if __name__ == "__main__":
    반복() if "--반복" in sys.argv else 한번()
