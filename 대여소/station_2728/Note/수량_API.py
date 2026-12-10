# 작성일 2026 - 12 - 09
# 작성자 - 신현진

"""서울 열린데이터광장 따릉이 API에서 8개 대여소의 시간별 수량을 받아 CSV에 붙입니다.

① 빠진 시간 채우기 : 대여소 운영현황(시간대별) bikeListHist  ─ 최근 7일 안의 지나간 시각 수량
   컴퓨터가 꺼져 있었거나 수집이 빠진 시간을, 켰을 때 최근 7일 안이면 다시 받아 옴
② 지금 시각       : bikeListHist 에 아직 없으면 실시간 대여정보 bikeList 로 받음

저장: project/Data/2728/7stations_realtime.csv
     (7stations_recent7days*.csv 와 같은 컬럼: 거치대수, 대여소명, 대여가능수량, 거치율, 위도, 경도, 대여소ID, 일시, 대여소번호)
인증키: 대여소/.env 의 SEOUL_API_KEY  (서울 열린데이터광장 일반 인증키, 기상청 키와 다름)

실행: python 수량_API.py
"""

import os
import sys
from pathlib import Path

import pandas as pd
import requests

폴더 = Path(__file__).resolve().parents[3] / 'Data' / '2728'
저장파일 = 폴더 / '7stations_realtime.csv'
기존파일들 = [폴더 / '7stations_recent7days.csv', 폴더 / '7stations_recent7days_2.csv', 저장파일]
주소 = 'http://openapi.seoul.go.kr:8088/{키}/json/{서비스}/{처음}/{끝}/{시각}'

# 대여소번호 → 대여소ID (7stations_recent7days*.csv 에 있는 대여소)
대여소들 = {1152: 'ST-1064', 2701: 'ST-1718', 2717: 'ST-2033', 2728: 'ST-2045',
          2733: 'ST-2050', 2745: 'ST-2412', 5052: 'ST-2871', 5096: 'ST-3251'}
번호 = {v: k for k, v in 대여소들.items()}
열순서 = ['거치대수', '대여소명', '대여가능수량', '거치율', '위도', '경도', '대여소ID', '일시', '대여소번호']


def 키읽기(이름='SEOUL_API_KEY'):
    """Note/ → 2728/ → 대여소/ 순서로 .env 를 찾아 이름=값 을 읽음. 없으면 환경변수."""
    for 폴더_ in Path(__file__).resolve().parents[:4]:
        파일 = 폴더_ / '.env'
        for 줄 in (파일.read_text(encoding='utf-8-sig').splitlines() if 파일.exists() else []):
            k, _, v = 줄.split(' #')[0].partition('=')
            if k.strip() == 이름 and v.strip(): return v.strip().strip('"')
    return os.environ.get(이름, '').strip()


def 받기(키, 시각=None):
    """시각(정시)이 있으면 bikeListHist, 없으면 실시간 bikeList.  한 번에 1000개까지라 나눠 받고, 8개를 다 찾으면 멈춤."""
    서비스, 묶음 = ('bikeListHist', 'getStationListHist') if 시각 is not None else ('bikeList', 'rentBikeStatus')
    찾을 = set(대여소들.values()); 줄들 = []
    for 처음 in range(1, 6001, 1000):
        url = 주소.format(키=키, 서비스=서비스, 처음=처음, 끝=처음 + 999, 시각=f'{시각:%Y%m%d%H}' if 시각 is not None else '')
        r = requests.get(url, timeout=30)
        본문 = r.json() if r.status_code == 200 else {}
        if 묶음 not in 본문:
            결과 = (본문.get('RESULT') or 본문) if isinstance(본문, dict) else {}   # '데이터 없음'은 RESULT 없이 CODE만 옴
            if 결과.get('CODE') == 'INFO-200': break                     # 해당 데이터 없음 (끝까지 받았거나 아직 안 올라온 시각)
            raise RuntimeError(f"따릉이 API 오류: {r.status_code} {결과.get('CODE', '')} {결과.get('MESSAGE', '')}")
        rows = 본문[묶음]['row']
        줄들 += [x for x in rows if x['stationId'] in 찾을]
        if {x['stationId'] for x in 줄들} >= 찾을 or len(rows) < 1000: break
    return 줄들


def 표로(줄들, 시각):
    return pd.DataFrame([{
        '거치대수': int(x['rackTotCnt']), '대여소명': x['stationName'], '대여가능수량': int(x['parkingBikeTotCnt']),
        '거치율': int(x['shared']), '위도': float(x['stationLatitude']), '경도': float(x['stationLongitude']),
        '대여소ID': x['stationId'], '일시': 시각.isoformat(sep=' '), '대여소번호': 번호[x['stationId']],
    } for x in 줄들], columns=열순서)


def 있는시각들():
    """이미 받아 둔 2728 수량의 시각 (기존 7일 파일 + 실시간 파일)"""
    q = [pd.read_csv(f, usecols=['일시', '대여소번호']) for f in 기존파일들 if f.exists()]
    if not q: return set()
    q = pd.concat(q); q = q[q['대여소번호'] == 2728]
    return set(pd.to_datetime(q['일시'].str[:19]).dt.tz_localize('Asia/Seoul'))


def main():
    키 = 키읽기()
    if not 키: raise SystemExit('대여소/.env 에 SEOUL_API_KEY= 서울 열린데이터광장 인증키를 넣어 주세요.')
    지금 = pd.Timestamp.now(tz='Asia/Seoul').floor('h')

    # ① 최근 7일(지금 제외) 중 빠진 시간 → bikeListHist
    있음 = 있는시각들()
    빠진 = [t for t in pd.date_range(지금 - pd.Timedelta(hours=167), 지금 - pd.Timedelta(hours=1), freq='h') if t not in 있음]
    새것 = []; 못받음 = []
    for t in 빠진:
        try:
            d = 표로(받기(키, t), t)
        except Exception as e:
            print(f'[수량] {t:%m-%d %H시} 실패: {e}'); d = pd.DataFrame()
        (새것.append(d) if len(d) else 못받음.append(t))
    if 빠진: print(f'[수량] 빠진 시간 {len(빠진)}개 중 {len(빠진) - len(못받음)}개 채움' + (f' (못 받음 {len(못받음)}개)' if 못받음 else ''))

    # ② 지금 시각 → bikeListHist 에 있으면 그 값, 아직 없으면 실시간 bikeList
    d = 표로(받기(키, 지금), 지금)
    if 2728 not in set(d['대여소번호']): d = 표로(받기(키), 지금)
    새것.append(d)

    새 = pd.concat(새것)
    옛 = pd.read_csv(저장파일) if 저장파일.exists() else pd.DataFrame(columns=열순서)
    합 = pd.concat([옛, 새]).drop_duplicates(['대여소번호', '일시'], keep='last').sort_values(['일시', '대여소번호'])
    합.to_csv(저장파일, index=False, encoding='utf-8-sig')
    없음 = sorted(set(대여소들) - set(d['대여소번호']))
    print(f'[수량] {지금:%Y-%m-%d %H:%M}  {len(d)}개 대여소' + (f' (못 찾음: {없음})' if 없음 else '') + f'  → {저장파일.name} {len(합)}줄')
    DB저장()
    return 지금.tz_localize(None)


# 수정일 2026 - 12 - 10 / 수정자 - 신현진 (통합 DB 수량기록 테이블에도 저장)
def DB저장():
    """수량 파일(7일 파일 + 실시간 파일)의 모든 대여소 수량을 DB 수량기록에 넣음. 이미 있는 시각은 수량만 덮어씀.
    DB가 안 되면(비밀번호 없음, MySQL 꺼짐 등) 알리기만 하고 CSV 흐름은 그대로 진행"""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))          # 대여소/db.py
        import db
        db.준비()
        q = pd.concat([pd.read_csv(f) for f in 기존파일들 if f.exists()])
        q['시각'] = pd.to_datetime(q['일시'].str[:19])
        q = q.drop_duplicates(['대여소번호', '시각'], keep='last')
        print(f'[DB] 수량 {db.수량_저장(q)}줄 저장')
    except Exception as e:
        print(f'[DB] 수량 저장 못 함 (CSV는 저장됨): {type(e).__name__} {e}')


if __name__ == '__main__':
    main()

# 수정일 2026 - 12 - 10 / 수정자 - Codex (저장소 루트 .env도 인증키 검색 경로에 포함)
