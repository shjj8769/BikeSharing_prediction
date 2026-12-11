# 작성일 2026 - 12 - 09
# 작성자 - 신현진
# 수정일 2026 - 12 - 11 / 수정자 - 신현진

"""따릉이 대여가능수량 예측 FastAPI 서버 진입점입니다.

각 대여소 폴더(대여소/station_<대여소번호>/)의 router를 모아서 /<대여소번호> 경로로 연결합니다.
기능 코드는 각 폴더에 있고, 여기에는 불러오기·연결하는 줄만 둡니다.

실행 (대여소 폴더에서):
    python main.py
    또는  uvicorn main:app --host 0.0.0.0 --port 8000
문서: http://localhost:8000/docs
"""

import os
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# `python main.py`로 실행해도 대여소 폴더의 station_<번호> 폴더를 불러올 수 있게 import 경로에 넣습니다.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from station_2717 import start_update as station_2717_update      # noqa: E402 실시간 갱신 최초 작업자 : 양태건
from station_2717 import router as station_2717_router            # noqa: E402 라우터 파일 최초 작업자 : 양태건
from station_2701 import router as station_2701_router, start_update as station_2701_update  # noqa: E402  라우터 및 실시간 갱신 최초 작업자 : 최현준
from station_2728 import router as station_2728_router            # noqa: E402  라우터 파일 최초 작업자 : 신현진
from station_2728 import start_update as station_2728_update      # noqa: E402  실시간 갱신 최초 작업자 : 신현진
from station_2733 import router as station_2733_router            # noqa: E402  라우터 파일 최초 작업자 : 신현진
from station_2733 import start_update as station_2733_update      # noqa: E402  실시간 갱신 최초 작업자 : 신현진
# 수정일 2026 - 12 - 10 / 수정자 - 남궁인성 (1152 라우터·갱신 연결)
from station_1152 import router as station_1152_router            # noqa: E402  라우터 파일 최초 작업자 : 남궁인성
from station_1152 import start_update as station_1152_update      # noqa: E402  실시간 갱신 최초 작업자 : 남궁인성
from station_5052 import router as station_5052_router, start_update as station_5052_update
# 수정일 2026 - 12 - 11 / 수정자 - 김병재 (5096 라우터·갱신 연결)
from station_5096 import router as station_5096_router            # noqa: E402  라우터 파일 최초 작업자 : 김병재
from station_5096 import start_update as station_5096_update      # noqa: E402  실시간 갱신 최초 작업자 : 김병재
from station_5052 import router as station_5052_router, start_update as station_5052_update  # noqa: E402  라우터 및 실시간 갱신 최초 작업자 : 허재영
# 수정일 2026 - 12 - 11 / 수정자 - 신현진 (관리자 로그인 router 연결)
from manager import router as manager_router                      # noqa: E402  라우터 파일 최초 작업자 : 신현진


# 서버가 켜지면 대여소마다 실시간 갱신(수량 → 날씨 → 예측, 매시간)을 별도 프로세스로 시작하고,
# 서버가 꺼지면 같이 끕니다.  갱신 없이 API만 켜려면:  $env:AUTO_UPDATE = "0"; python main.py
@asynccontextmanager
async def lifespan(app: FastAPI):
    updates = []
    try:
        if os.getenv("AUTO_UPDATE", "1") != "0":
            updates.append(station_2728_update())
            updates.append(station_2733_update())
            updates.append(station_1152_update())
            updates.append(station_5052_update())
            if os.getenv("AUTO_UPDATE_2701", "1") != "0":
                updates.append(station_2701_update())
            if os.getenv("AUTO_UPDATE_5096", "1") != "0":           # 수정일 2026 - 12 - 11 / 수정자 - 김병재
                updates.append(station_5096_update())
        if os.getenv("AUTO_UPDATE", "1") != "0" and os.getenv("AUTO_UPDATE_2717", "1") != "0":
            updates.append(station_2717_update())
        yield
    finally:
        for process in updates:
            process.terminate()
        for process in updates:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    # 수정일 2026 - 12 - 11 / 수정자 - 남궁인성 (중복 yield·갱신 시작 제거, 위 수명주기로 통합)


app = FastAPI(
    title="따릉이 대여가능수량 예측 API",
    version="1.0.0",
    description="대여소별 현재 수량, 최근 수량, 앞으로 48시간 예측을 조회합니다. 모든 API는 GET입니다.",
    lifespan=lifespan,
)

# Flutter 앱(에뮬레이터·웹)에서 호출할 수 있게 허용합니다. 조회는 GET, 관리자 로그인만 POST입니다.
# 수정일 2026 - 12 - 11 / 수정자 - 신현진 (관리자 로그인용 POST 허용)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


@app.get("/health", tags=["Health"], summary="서버 상태 확인")
def health() -> dict[str, str]:
    """데이터 파일을 읽지 않고 서버가 켜져 있는지만 확인합니다."""

    return {"status": "ok", "service": "bike-sharing-prediction"}


# 2728 마곡나루역 3번 출구 router: 현재 수량·최근 수량·48시간 예측을 /2728 하위 경로로 연결합니다.
#   - 현재 수량   : /2728/now
#   - 최근 수량   : /2728/history?hours=168
#   - 48시간 예측 : /2728/prediction
# 라우터 파일 최초 작업자 : 신현진 (station_2728/api.py)
app.include_router(station_2728_router, prefix="/2728", tags=["2728 마곡나루역 3번 출구"])
 # 최초 작업자 : 최현준(station_2701/api.py)
app.include_router(station_2701_router, prefix="/2701", tags=["2701 마곡나루역 5번 출구 뒤편"])  


# 2717 LG유플러스 마곡사옥 router: 현재 수량·최근 수량·48시간 예측을 /2717 하위 경로로 연결합니다.
#   - 현재 수량   : /2717/now
#   - 최근 수량   : /2717/history?hours=168
#   - 48시간 예측 : /2717/prediction
# 라우터 파일 최초 작업자 : 양태건 (station_2717/api.py)
app.include_router(station_2717_router, prefix="/2717", tags=["2717 LG유플러스 마곡사옥"])

# 최초 작업자 : 허재영(station_5052/api.py)
app.include_router(station_5052_router, prefix="/5052", tags=["5052 마곡역 7번 출구"])  

# 수정일 2026 - 12 - 10 / 수정자 - 남궁인성 (1152 API를 기존 공통 서버에 연결)
# 라우터 파일 최초 작업자 : 남궁인성 (station_1152/api.py)
app.include_router(station_1152_router, prefix="/1152", tags=["1152 마곡역 교차로"])

# 2733 마곡13단지 정문 앞 router: 현재 수량·최근 수량·48시간 예측을 /2733 하위 경로로 연결합니다.
#   - 현재 수량   : /2733/now
#   - 최근 수량   : /2733/history?hours=168
#   - 48시간 예측 : /2733/prediction
# 라우터 파일 최초 작업자 : 신현진 (station_2733/api.py)
app.include_router(station_2733_router, prefix="/2733", tags=["2733 마곡13단지 정문 앞"])

# 5096 LG사이언스파크 E14동 router: 현재 수량·최근 수량·48시간 예측을 /5096 하위 경로로 연결합니다.
#   - 현재 수량   : /5096/now
#   - 최근 수량   : /5096/history?hours=168
#   - 48시간 예측 : /5096/prediction
# 라우터 파일 최초 작업자 : 김병재 (station_5096/api.py)
app.include_router(station_5096_router, prefix="/5096", tags=["5096 LG사이언스파크 E14동"])

# 관리자 로그인 router: DB `관리자` 테이블과 아이디·비밀번호를 비교합니다.
#   - 로그인 : POST /manager/login  {"id": "...", "password": "..."}
# 라우터 파일 최초 작업자 : 신현진 (manager.py)
app.include_router(manager_router, prefix="/manager", tags=["관리자"])

# 다른 대여소도 같은 방식으로 추가합니다. (station_<번호>/__init__.py 에서 router를 내보내기)
#   위쪽 import 자리에:  from station_<번호> import router as station_<번호>_router   # 라우터 파일 최초 작업자 : 이름
#   여기에:
# # <번호> <대여소 이름> router: ... 를 /<번호> 하위 경로로 연결합니다.
# # 라우터 파일 최초 작업자 : 이름 (station_<번호>/api.py)
# app.include_router(station_<번호>_router, prefix="/<번호>", tags=["<번호> <대여소 이름>"])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=os.getenv("API_HOST") or "0.0.0.0", port=int(os.getenv("API_PORT") or "8000"))

# 수정일 2026 - 12 - 09 / 수정자 - 신현진 (서버 시작·종료 때 대여소별 실시간 갱신을 같이 켜고 끄기)
# 수정일 2026 - 12 - 09 / 수정자 - 신현진 (대여소 폴더 이름 <번호> → station_<번호>, import 문으로 변경)
# 수정일 2026 - 12 - 10 / 수정자 - 신현진 (2733 마곡13단지 정문 앞 router·실시간 갱신 추가)

# 수정일 2026 - 12 - 10 / 수정자 - Codex (2717 CSV 스냅샷 조회 라우터 연결)
