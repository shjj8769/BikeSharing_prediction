# 작성일 2026 - 12 - 09
# 작성자 - 신현진

"""2728 마곡나루역 3번 출구 router와 실시간 갱신 시작 함수를 서버 진입점(대여소/main.py)에 제공합니다."""

from .api import router
from .update import start_update

# 수정일 2026 - 12 - 09 / 수정자 - 신현진 (서버가 켜질 때 실시간 갱신을 같이 시작하도록 start_update 추가)
