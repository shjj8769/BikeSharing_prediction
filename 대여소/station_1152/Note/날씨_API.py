# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""1152 KMA 관측과 API허브 typ02 지점 예보. 인증키는 공통 .env만 사용."""
import re
import json
import numpy as np
import pandas as pd
import requests
from .공통설정 import DATA,WEATHER,APIError,setting,now,local_time,save_csv

HUB='https://apihub.kma.go.kr/api/typ01'

def _get(url,params,session=None):
    try:
        response=(session or requests).get(url,params=params,timeout=40)
        response.raise_for_status();return response.text
    except requests.RequestException:raise APIError('KMA 연결·인증·할당량을 확인하세요.') from None

def 수치(value):
    text=str(value).strip()
    if text in ('강수없음','적설없음'):return 0.
    if not re.fullmatch(r'-?\d+(?:\.\d+)?\s*(?:mm|cm|m/s|%)?',text):return np.nan
    result=float(re.search(r'-?\d+(?:\.\d+)?',text).group())
    return result if result>-50 else np.nan

def 체감온도(frame):
    t=frame['기온'];w=frame['풍속(m/s)']
    value=13.12+.6215*t-11.37*(w*3.6)**.16+.3965*t*(w*3.6)**.16
    return value.where((t<=10)&(w>=1.3))

def 표파싱(text):
    lines=text.splitlines()
    header=next((line.lstrip('# ').split() for line in lines
                 if line.startswith('#') and re.search(r'YYMMDDHHMI|\bTM\b',line) and 'STN' in line),None)
    if header is None:raise APIError('KMA 관측 응답 헤더가 없습니다.')
    rows=[line.split() for line in lines if line[:1].isdigit()]
    if not rows:return pd.DataFrame()
    frame=pd.DataFrame([row[:len(header)] for row in rows],columns=header)
    frame['일시']=pd.to_datetime(frame[header[0]],format='%Y%m%d%H%M',errors='coerce')
    return frame

def 관측받기(start,end,인증키=None,session=None):
    key=인증키 or setting('KMA_API_KEY')
    start=local_time(start).floor('h');end=local_time(end).floor('h')
    if end>now() or end<start or end-start>pd.Timedelta(days=7):raise ValueError('관측 기간은 과거 최대 7일입니다.')
    rows=[]
    for at in pd.date_range(start,end,freq='h'):
        raw=표파싱(_get(HUB+'/url/awsh.php',{'tm':at.strftime('%Y%m%d%H%M'),'stn':404,'help':1,'authKey':key},session))
        if raw.empty:continue
        raw=raw.loc[raw['일시'].eq(at)&pd.to_numeric(raw['STN'],errors='coerce').eq(404)]
        if raw.empty:continue
        row={'일시':at,'관측지점':404,'수집시각':now(),'출처':'KMA AWS404'}
        for source,column in [('TA','기온'),('WS','풍속(m/s)'),('HM','상대습도(%)'),('RN_HR1','시간강수량(mm)')]:
            number=수치(raw.iloc[-1].get(source))
            row[column]=number if column=='기온' or number>=0 else np.nan
        row['적설깊이(cm)']=np.nan;rows.append(row)
    frame=pd.DataFrame(rows,columns=['일시','관측지점','수집시각','출처']+WEATHER)
    if not rows:return frame
    frame=pd.DataFrame(rows)
    snow=표파싱(_get(HUB+'/url/kma_sfctm3.php',{'tm1':start.strftime('%Y%m%d%H%M'),'tm2':end.strftime('%Y%m%d%H%M'),'stn':108,'help':1,'authKey':key},session))
    if not snow.empty and 'SD_TOT' in snow:
        snow=snow.loc[pd.to_numeric(snow['STN'],errors='coerce').eq(108)].drop_duplicates('일시')
        depth=snow.set_index('일시')['SD_TOT'].map(수치)
        frame['적설깊이(cm)']=frame['일시'].map(depth.where(depth>=0));frame['적설관측지점']=108
    frame['체감온도']=체감온도(frame)
    return frame

def 예보받기(발표시각=None,시간수=48,인증키=None,session=None):
    if not 1<=시간수<=72:raise ValueError('시간수는 1~72입니다.')
    received=now();limit=received-pd.Timedelta(minutes=20)
    candidates=pd.date_range(limit.normalize()-pd.Timedelta(days=1),limit,freq='h')
    issue=local_time(발표시각) if 발표시각 else max(t for t in candidates if t.hour in (2,5,8,11,14,17,20,23))
    if issue>received or issue.minute or issue.second or issue.hour not in (2,5,8,11,14,17,20,23):raise ValueError('KMA 공식 발표 정시를 지정하세요.')
    payload=_get('https://apihub.kma.go.kr/api/typ02/openApi/VilageFcstInfoService_2.0/getVilageFcst',
        {'authKey':인증키 or setting('KMA_API_KEY'),'dataType':'JSON','pageNo':1,'numOfRows':2000,
         'base_date':issue.strftime('%Y%m%d'),'base_time':issue.strftime('%H%M'),'nx':58,'ny':126},session)
    try:
        body=json.loads(payload)['response']
        if body['header']['resultCode']!='00':raise ValueError()
        items=body['body']['items']['item']
    except (KeyError,TypeError,ValueError):raise APIError('KMA 예보 응답 오류') from None
    times=pd.date_range(received.floor('h')+pd.Timedelta(hours=1),periods=시간수,freq='h')
    rows={t:{'예보시각':t} for t in times}
    mapping={'TMP':'기온','WSD':'풍속(m/s)','REH':'상대습도(%)','PCP':'시간강수량(mm)'}
    for item in items:
        at=pd.to_datetime(item['fcstDate']+item['fcstTime'],format='%Y%m%d%H%M')
        if at not in rows:continue
        category=item['category'];value=item['fcstValue']
        if category in mapping:rows[at][mapping[category]]=수치(value)
        if category in ('PCP','SNO'):rows[at][category+'_원문']=value
    frame=pd.DataFrame(rows.values())
    for column in WEATHER:
        if column not in frame:frame[column]=np.nan
    for column in ('시간강수량(mm)','풍속(m/s)','상대습도(%)'):frame[column]=frame[column].where(frame[column]>=0)
    frame['체감온도']=체감온도(frame)
    frame['공식발표시각']=issue;frame['가용시각']=received;frame['발표시각']=received
    frame['출처']='KMA APIhub typ02';frame['격자X']=58;frame['격자Y']=126
    return frame

def 날씨저장(frame,예보=False):
    if frame.empty:return None
    frame=frame.copy()
    if not 예보:frame['관측시각']=frame['일시']
    return save_csv(frame,DATA/('1152_test_날씨_예보.csv' if 예보 else '1152_test_날씨_관측.csv'),
                    ['발표시각','예보시각'] if 예보 else ['관측시각'])
