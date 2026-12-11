# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""1152 실제 재고 수집. 비정시 수신을 과거 정시로 소급하지 않습니다."""
import pandas as pd
import requests
from .공통설정 import DATA,STATION_ID,STATION_NUMBER,APIError,setting,now,local_time,save_csv

def _request(service,start,end,at=None,key=None,session=None):
    key=key or setting('SEOUL_API_KEY')
    url=f'http://openapi.seoul.go.kr:8088/{key}/json/{service}/{start}/{end}/'
    if at is not None:url+=local_time(at).strftime('%Y%m%d%H')+'/'
    try:
        response=(session or requests).get(url,timeout=25)
        response.raise_for_status();body=response.json()
    except (requests.RequestException,ValueError):raise APIError('서울 API 연결·응답 오류') from None
    names=['rentBikeStatus','bikeList'] if service=='bikeList' else ['getStationListHist','bikeListHist']
    payload=next((body[n] for n in names if n in body),{})
    code=payload.get('RESULT',body.get('RESULT',body)).get('CODE')
    if code=='INFO-200':return [],True
    if code!='INFO-000':raise APIError('서울 API 인증·활용신청·할당량을 확인하세요.')
    return payload.get('row',[]),False

def _find(at=None,key=None,session=None):
    service='bikeListHist' if at is not None else 'bikeList'
    seen=set()
    for start in range(1,30001,1000):
        rows,empty=_request(service,start,start+999,at,key,session)
        if empty or not rows:break
        signature=tuple(str(r.get('stationId')) for r in rows)
        if signature in seen:raise APIError('서울 API 페이지 반복')
        seen.add(signature)
        for row in rows:
            if str(row.get('stationId'))!=STATION_ID:continue
            if at is not None and pd.to_datetime(str(row.get('stationDt','')),format='%Y%m%d%H',errors='coerce')!=at:continue
            quantity=pd.to_numeric(row.get('parkingBikeTotCnt'),errors='coerce')
            if pd.isna(quantity) or quantity<0:raise APIError('유효한 실제 재고가 없습니다.')
            received=now();measured=received if at is None else at
            return {'일시':measured,'수집시각':received,'시간슬롯':measured.floor('h'),
                '대여소번호':STATION_NUMBER,'대여가능수량':quantity,
                '거치대수':pd.to_numeric(row.get('rackTotCnt'),errors='coerce'),
                '정시표본':at is not None or received.minute<2,'출처':f'서울 {service}'}
    return None

def 현재수량받기(인증키=None,session=None):
    row=_find(key=인증키,session=session)
    if row is None:raise APIError('1152 현재 재고가 없습니다.')
    return pd.DataFrame([row])

def 과거수량받기(시작,끝,인증키=None,session=None):
    rows=[row for at in pd.date_range(local_time(시작),local_time(끝),freq='h')
          if (row:=_find(at,인증키,session)) is not None]
    return pd.DataFrame(rows)

def 수량저장(frame):
    if frame.empty:return None
    save_csv(frame,DATA/'1152_재고_원시표본.csv',['일시','출처'])
    exact=frame.loc[frame['정시표본'].eq(True)].copy()
    if len(exact):
        exact['일시']=exact['시간슬롯']
        save_csv(exact,DATA/'1152_실시간_관측.csv',['일시','대여소번호'])
    return len(frame)
