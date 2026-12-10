# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""2728과 같은 응답 형식의 1152 읽기 전용 API. 요청 중에는 학습하지 않습니다."""
import json
import pandas as pd
from fastapi import APIRouter,HTTPException,Query
from .Note.공통설정 import DATA,LATITUDE,LONGITUDE,now as current_time,local_time

router=APIRouter()

def read(path):
    try:return pd.read_csv(path,encoding='utf-8-sig') if path.exists() else pd.DataFrame()
    except (OSError,ValueError):raise HTTPException(500,'1152 데이터 파일을 읽지 못했습니다.') from None

def read_counts(raw=False):
    names=['api/7stations_recent7days.csv','api/7stations_recent7days_2.csv','1152_실시간_관측.csv']
    if raw:names.append('1152_재고_원시표본.csv')
    frames=[]
    for name in names:
        frame=read(DATA/name)
        if frame.empty:continue
        frame=frame.loc[pd.to_numeric(frame['대여소번호'],errors='coerce').eq(1152)].copy()
        if '일시' in frame:
            times=frame['일시']
            if '시간슬롯' in frame:times=times.combine_first(frame['시간슬롯'])
        else:times=frame['시간슬롯']
        if name=='1152_재고_원시표본.csv' and '수집시각' in frame:times=frame['수집시각'].combine_first(times)
        frame['시각']=times.map(local_time)
        frames.append(frame)
    if not frames:raise HTTPException(404,'1152 실제 수량 데이터가 없습니다.')
    result=pd.concat(frames,ignore_index=True).dropna(subset=['시각','대여가능수량'])
    result=result.loc[result['시각']<=current_time()]
    if result.empty:raise HTTPException(404,'현재 이전의 실제 수량이 없습니다.')
    return result.drop_duplicates('시각',keep='last').sort_values('시각')

@router.get('/now',summary='1152 현재 대여가능수량')
def now():
    frame=read_counts(raw=True);row=frame.iloc[-1]
    racks=frame['거치대수'].dropna() if '거치대수' in frame else pd.Series(dtype=float)
    return {'station':1152,'name':'마곡역 교차로','time':str(row['시각']),
            'count':int(row['대여가능수량']),'docks':int(racks.iloc[-1]) if len(racks) else None,
            'lat':LATITUDE,'lon':LONGITUDE,'stale':bool(current_time()-row['시각']>pd.Timedelta(hours=1))}

@router.get('/history',summary='1152 최근 대여가능수량')
def history(hours:int=Query(168,ge=1,le=336)):
    frame=read_counts();frame=frame.loc[frame['시각']>frame['시각'].max()-pd.Timedelta(hours=hours)]
    return {'station':1152,'items':[{'time':str(row['시각']),'count':int(row['대여가능수량'])} for _,row in frame.iterrows()]}

@router.get('/prediction',summary='1152 앞으로 48시간 예측')
def prediction():
    path=DATA/'1152_48시간예측.csv';snapshot=not path.exists()
    frame=read(DATA/'예시결과/최신48시간_예측.csv' if snapshot else path)
    if frame.empty:raise HTTPException(404,'1152 예측 파일이 없습니다. 갱신을 먼저 실행하세요.')
    frame['기준시각']=frame['기준시각'].map(local_time)
    base=frame['기준시각'].max();frame=frame.loc[frame['기준시각'].eq(base)].sort_values('몇시간뒤')
    items=pd.DataFrame({'time':frame['목표시각'],'hours_ahead':frame['몇시간뒤'],
                        'day_type':frame['종류'],'model':'StrictMultistage1152','count':frame['예측대수']})
    return {'station':1152,'base_time':str(base),'snapshot':snapshot,
            'stale':bool(current_time()-base>pd.Timedelta(hours=1)),
            'items':json.loads(items.to_json(orient='records',force_ascii=False))}
