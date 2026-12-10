# 작성일 2026 - 12 - 10
# 작성자 - 신현진

"""따릉이 통합 DB (MySQL `bikes`) 연결과 저장·조회.  모든 대여소가 같이 씁니다.

테이블 2개
- 수량기록 : 대여소번호 × 시각(정시) 한 줄.
            대여가능수량 = 따릉이 API 실제값 (수량_API.py가 매시간 넣음)
            예측_1h~4h  = 그 시각을 1~4시간 전에 예측한 값 (예측_만들기.py가 넣음, 48시간 예측 중 1~4시간 뒤만)
            오차_1h~4h  = 예측 - 실제  (MySQL이 자동 계산, 둘 중 하나라도 없으면 NULL)
- 관리자   : 아이디, 비밀번호(해시. 평문 저장 안 함)

설정: 대여소/.env 의 DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
처음 한 번:  python db.py          (DB·테이블 만들기. 이미 있으면 그대로)
관리자 추가: python db.py 관리자 <아이디> <비밀번호>
"""

import hashlib
import hmac
import os
import secrets
import sys
from pathlib import Path

import pandas as pd
import pymysql
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / '.env')
예측칸 = (1, 2, 3, 4)                                   # 몇 시간 뒤 예측을 저장할지


def 설정():
    return dict(host=os.getenv('DB_HOST', '127.0.0.1'), port=int(os.getenv('DB_PORT') or 3306),
                user=os.getenv('DB_USER', 'root'), password=os.getenv('DB_PASSWORD', ''), charset='utf8mb4')


def connect():
    return pymysql.connect(**설정(), database=os.getenv('DB_NAME', 'bikes'), cursorclass=pymysql.cursors.DictCursor, autocommit=True)


def 준비():
    """DB와 테이블이 없으면 만듦 (있으면 그대로)"""
    이름 = os.getenv('DB_NAME', 'bikes')
    with pymysql.connect(**설정()) as c, c.cursor() as cur:
        cur.execute(f'CREATE DATABASE IF NOT EXISTS `{이름}` DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci')
    예측 = ',\n'.join(f'  `예측_{k}h` FLOAT NULL' for k in 예측칸)
    오차 = ',\n'.join(f'  `오차_{k}h` FLOAT AS (`예측_{k}h` - `대여가능수량`) VIRTUAL' for k in 예측칸)
    with connect() as c, c.cursor() as cur:
        cur.execute(f'''CREATE TABLE IF NOT EXISTS `수량기록` (
  `대여소번호` INT NOT NULL,
  `시각` DATETIME NOT NULL,
  `대여가능수량` INT NULL,
{예측},
{오차},
  PRIMARY KEY (`대여소번호`, `시각`)
) DEFAULT CHARSET=utf8mb4''')
        cur.execute('''CREATE TABLE IF NOT EXISTS `관리자` (
  `아이디` VARCHAR(50) PRIMARY KEY,
  `비밀번호` VARCHAR(255) NOT NULL
) DEFAULT CHARSET=utf8mb4''')


def 수량_저장(표):
    """표: 대여소번호, 시각, 대여가능수량 칸.  같은 대여소·시각이 있으면 수량만 새 값으로 바꿈 (예측은 그대로)"""
    줄 = [(int(a), pd.Timestamp(b).to_pydatetime(), int(c)) for a, b, c in 표[['대여소번호', '시각', '대여가능수량']].itertuples(index=False)]
    with connect() as c, c.cursor() as cur:
        cur.executemany('INSERT INTO `수량기록` (`대여소번호`, `시각`, `대여가능수량`) VALUES (%s, %s, %s) '
                        'ON DUPLICATE KEY UPDATE `대여가능수량` = VALUES(`대여가능수량`)', 줄)
    return len(줄)


def 수량_읽기(대여소번호):
    """그 대여소의 시각별 실제 수량 (시각 순, 수량 있는 줄만) → Series"""
    with connect() as c, c.cursor() as cur:
        cur.execute('SELECT `시각`, `대여가능수량` FROM `수량기록` WHERE `대여소번호` = %s AND `대여가능수량` IS NOT NULL ORDER BY `시각`', (대여소번호,))
        r = cur.fetchall()
    return pd.Series([x['대여가능수량'] for x in r], pd.DatetimeIndex([x['시각'] for x in r]), dtype=float)


def 예측_저장(대여소번호, 예측표):
    """예측표: 시각, 몇시간뒤, 예측대수 칸 (48시간 예측 결과).  1~4시간 뒤만 골라 예측_kh 칸에 넣음 (수량은 그대로)"""
    n = 0
    with connect() as c, c.cursor() as cur:
        for k in 예측칸:
            d = 예측표[예측표['몇시간뒤'] == k]
            줄 = [(int(대여소번호), pd.Timestamp(t).to_pydatetime(), float(v)) for t, v in d[['시각', '예측대수']].itertuples(index=False)]
            cur.executemany(f'INSERT INTO `수량기록` (`대여소번호`, `시각`, `예측_{k}h`) VALUES (%s, %s, %s) '
                            f'ON DUPLICATE KEY UPDATE `예측_{k}h` = VALUES(`예측_{k}h`)', 줄)
            n += len(줄)
    return n


# ── 관리자 (비밀번호는 PBKDF2-SHA256 해시로 저장: 'pbkdf2$반복$소금$해시') ──
def _해시(비밀번호, 소금, 반복=200_000):
    return hashlib.pbkdf2_hmac('sha256', 비밀번호.encode(), bytes.fromhex(소금), 반복).hex()


def 관리자_추가(아이디, 비밀번호):
    소금 = secrets.token_hex(16)
    with connect() as c, c.cursor() as cur:
        cur.execute('INSERT INTO `관리자` (`아이디`, `비밀번호`) VALUES (%s, %s) ON DUPLICATE KEY UPDATE `비밀번호` = VALUES(`비밀번호`)',
                    (아이디, f'pbkdf2$200000${소금}${_해시(비밀번호, 소금)}'))


def 관리자_확인(아이디, 비밀번호):
    """아이디·비밀번호가 맞으면 True"""
    with connect() as c, c.cursor() as cur:
        cur.execute('SELECT `비밀번호` FROM `관리자` WHERE `아이디` = %s', (아이디,))
        r = cur.fetchone()
    if not r: return False
    _, 반복, 소금, 값 = r['비밀번호'].split('$')
    return hmac.compare_digest(_해시(비밀번호, 소금, int(반복)), 값)


if __name__ == '__main__':
    준비()
    if len(sys.argv) == 4 and sys.argv[1] == '관리자':
        관리자_추가(sys.argv[2], sys.argv[3]); print(f'관리자 {sys.argv[2]} 저장')
    print('DB 준비 완료:', os.getenv('DB_NAME', 'bikes'))
