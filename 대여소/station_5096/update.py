# 작성일 2026 - 12 - 11
# 작성자 - byeongjae

"""서버(대여소/main.py)가 켜질 때 5096 실시간 갱신(Note/갱신.py --반복)을 별도 프로세스로 시작합니다.

갱신.py --반복 이 하는 일 (켜자마자 한 번, 그 뒤 매시 10분마다):
  ① 따릉이 수량 (Note/수량.py)          : 최근 7일 중 빠진 시간을 채우고 지금 수량 받기
  ② 날씨 + 48시간 예측 (Note/예측_만들기.py) : Open-Meteo ecmwf_ifs → 저장한 모델로 예측
예측은 별도 프로세스라 그동안에도 API 응답은 느려지지 않습니다. 서버가 꺼지면 main.py 가 이 프로세스도 같이 끕니다.
"""

import os
import subprocess
import sys
from pathlib import Path

NOTE = Path(__file__).resolve().parent / "Note"


def start_update() -> subprocess.Popen:
    """갱신.py --반복 을 Note 폴더에서 시작하고 프로세스를 돌려줍니다. (로그는 서버 터미널에 같이 나옴)"""

    env = os.environ | {"PYTHONIOENCODING": "utf-8"}           # 한글 로그가 Windows 터미널에서 깨지지 않게
    return subprocess.Popen([sys.executable, "-u", str(NOTE / "갱신.py"), "--반복"], cwd=NOTE, env=env)
