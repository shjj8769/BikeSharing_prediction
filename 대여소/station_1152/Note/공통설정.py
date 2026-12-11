# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""1152 경로·공통 인증키·원자적 CSV 저장."""
from pathlib import Path
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT.parents[1]/'Data/1152'
MODEL_PATH=ROOT/'model.joblib'
STATION_NUMBER=1152
STATION_ID='ST-1064'
LATITUDE,LONGITUDE=37.55831146,126.82652283
WEATHER=['기온','체감온도','시간강수량(mm)','적설깊이(cm)','풍속(m/s)','상대습도(%)']

class APIError(RuntimeError):
    pass

def now():
    return pd.Timestamp.now(tz='Asia/Seoul').tz_localize(None)

def local_time(value):
    result=pd.Timestamp(value)
    return result.tz_convert('Asia/Seoul').tz_localize(None) if result.tzinfo else result

def setting(name,required=True):
    path=ROOT.parent/'.env'
    for line in path.read_text(encoding='utf-8-sig').splitlines() if path.exists() else []:
        key,sep,value=line.partition('=')
        if sep and key.strip()==name:
            value=value.split(' #',1)[0].strip().strip('"\'')
            if value:return value
    if required:raise APIError(f'대여소/.env에 {name}를 설정하세요.')
    return ''

def save_csv(frame,path,keys=None):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if keys and path.exists():frame=pd.concat([pd.read_csv(path),frame],ignore_index=True)
    if keys:
        for key in keys:
            if key=='일시' and '시간슬롯' in frame:frame[key]=frame[key].combine_first(frame['시간슬롯'])
            if key=='발표시각' and '가용시각' in frame:frame[key]=frame[key].combine_first(frame['가용시각'])
            if '시각' in key or key in ('일시','시간슬롯'):frame[key]=frame[key].map(local_time)
        frame=frame.drop_duplicates(keys,keep='first')
    temporary=path.with_name(path.name+'.tmp')
    frame.to_csv(temporary,index=False,encoding='utf-8-sig',date_format='%Y-%m-%d %H:%M:%S')
    temporary.replace(path)
    return path
