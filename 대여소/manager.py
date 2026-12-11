# 작성일 2026 - 12 - 11
# 작성자 - 신현진

"""관리자 로그인 API.  DB `bikes`의 `관리자` 테이블(아이디, 비밀번호 해시)과 비교합니다.

- POST /manager/login   body: {"id": "...", "password": "..."}
    성공 200 → {"login": true, "id": "..."}
    실패 401 → 아이디가 없거나 비밀번호가 틀림 (어느 쪽인지는 알려주지 않음)
    DB 오류 503 → DB 연결 실패 (.env의 DB 설정 확인)

관리자 계정 추가는 API로 열지 않고 DB 관리자가 직접 합니다:
    python db.py 관리자 <아이디> <비밀번호>
"""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

import db

router = APIRouter()
logger = logging.getLogger(__name__)


class LoginRequest(BaseModel):
    id: str = Field(min_length=1, max_length=50, description="관리자 아이디")
    password: str = Field(min_length=1, max_length=200, description="비밀번호")


class LoginResponse(BaseModel):
    login: bool
    id: str


@router.post("/login", response_model=LoginResponse, summary="관리자 로그인",
             responses={401: {"description": "아이디 또는 비밀번호가 틀림"},
                        503: {"description": "DB 연결 실패"}})
def login(body: LoginRequest) -> LoginResponse:
    """아이디·비밀번호가 `관리자` 테이블과 맞는지 확인합니다."""

    try:
        ok = db.관리자_확인(body.id, body.password)
    except Exception:
        logger.exception("관리자 확인 중 DB 오류")
        raise HTTPException(503, "DB에 연결하지 못했습니다.") from None
    if not ok:
        raise HTTPException(401, "아이디 또는 비밀번호가 올바르지 않습니다.")
    return LoginResponse(login=True, id=body.id)
