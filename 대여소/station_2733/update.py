# 작성일 2026 - 12 - 10
# 작성자 - 신현진
# (2728 코드를 복사해 2733 마곡13단지 정문 앞용으로 바꿈)

"""서버(대여소/main.py)가 켜질 때 2733 실시간 갱신(Note/갱신.py --반복)을 별도 프로세스로 시작합니다.

갱신.py --반복 이 하는 일 (켜자마자 한 번, 그 뒤 매시간 10분마다):
  ① 따릉이 수량 (수량_API.py)  : 꺼져 있던 동안 빠진 시간(최근 7일 안)을 채우고 지금 수량 받기
  ② 기상청 날씨 (날씨_API.py)  : 관측(지금까지) + 예보(앞으로 48시간)
  ③ 48시간 예측 (예측_만들기.py)
예측 계산(약 3분 20초)은 별도 프로세스에서 하므로 그동안에도 API 응답은 느려지지 않습니다.
서버가 꺼지면 main.py 가 이 프로세스도 같이 끕니다.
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
