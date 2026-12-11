# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""공통 main.py에서 시작하고 종료하는 1152 갱신 프로세스."""
import os
from pathlib import Path
import subprocess
import sys

def start_update():
    cwd=Path(__file__).resolve().parents[1]
    env=os.environ|{'PYTHONIOENCODING':'utf-8'}
    options={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
    return subprocess.Popen([sys.executable,'-u','-m','station_1152.Note.갱신'],cwd=cwd,env=env,**options)
