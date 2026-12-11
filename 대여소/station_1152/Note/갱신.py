# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
"""1152 매시간 수집·저장 모델 재사용·48시간 예측. main.py가 프로세스를 관리합니다."""
import argparse
import hashlib
import json
import time
import joblib
import pandas as pd
from .공통설정 import DATA,MODEL_PATH,now,local_time,save_csv,APIError
from .대여소_API import 현재수량받기,과거수량받기,수량저장
from .날씨_API import 관측받기,예보받기,날씨저장

def backfill(end):
    known=set()
    for name in ('api/7stations_recent7days.csv','1152_실시간_관측.csv'):
        path=DATA/name
        if not path.exists():continue
        frame=pd.read_csv(path);frame=frame.loc[pd.to_numeric(frame['대여소번호'],errors='coerce').eq(1152)]
        times=frame['일시'].combine_first(frame['시간슬롯']) if '일시' in frame and '시간슬롯' in frame else frame['일시' if '일시' in frame else '시간슬롯']
        known.update(times.map(local_time))
    missing=[t for t in pd.date_range(end-pd.Timedelta(hours=167),end,freq='h') if t not in known]
    for at in missing:수량저장(과거수량받기(at,at))
    return len(missing)

def observations():
    end=now().floor('h')-pd.Timedelta(hours=1);start=end-pd.Timedelta(hours=6)
    path=DATA/'1152_test_날씨_관측.csv'
    if path.exists():
        frame=pd.read_csv(path);column='일시' if '일시' in frame else '관측시각'
        latest=frame[column].map(local_time).max()
        if pd.notna(latest):start=max(end-pd.Timedelta(hours=167),min(start,latest+pd.Timedelta(hours=1)))
    return 날씨저장(관측받기(start,end))

def model_signature():
    from . import 모델
    from pathlib import Path
    digest=hashlib.sha256(Path(모델.__file__).read_bytes())
    for folder in ('1152_예측학습','강수량'):
        for path in sorted((DATA/folder).rglob('*.csv')):
            digest.update(str(path.relative_to(DATA)).encode());digest.update(path.read_bytes())
    for pattern in ('대여_*.csv','반납_*.csv'):
        for path in sorted(DATA.glob(pattern)):digest.update(path.read_bytes())
    return digest.hexdigest()

def fill_lags(frame,at,quantities,is_rest):
    if at not in frame.index:return
    hour=pd.Timedelta(hours=1);k=int(frame.at[at,'k']);target=at+k*hour
    def value(t):return quantities.get(t,float('nan')) if t<=at else float('nan')
    current=value(at);days=(k+23)//24
    updates={'지금_수량':current,'변화1':current-value(at-hour),'변화3':current-value(at-3*hour),
             '지금_6':value(at-6*hour),'지금_12':value(at-12*hour),'수량_7일전':value(target-168*hour),
             '어제_수량':value(target-pd.Timedelta(days=days)),
             '최대24':quantities.loc[at-23*hour:at].max(),'최소24':quantities.loc[at-23*hour:at].min(),
             '평균7일':quantities.loc[at-167*hour:at].mean()}
    updates['변화_어제']=updates['어제_수량']-value(at-pd.Timedelta(days=days))
    times=[target-pd.Timedelta(days=j) for j in range(1,8)]
    samples=pd.Series([value(t) for t in times],index=times)
    updates['수량_같은시']=samples.mean()
    updates['수량_같은종류']=samples.loc[is_rest(samples.index)==is_rest([target])[0]].mean()
    for key,value_ in updates.items():frame.loc[at,key]=value_

def load_actual():
    from .모델 import load_project_data
    actual=load_project_data();observed=actual.loc[actual.index<=now().floor('h'),'수량'].dropna()
    if observed.empty:raise APIError('예측 기준시각의 실제 정시 재고가 없습니다.')
    at=observed.index.max();actual=actual.loc[:at].copy()
    return actual,at

# 수정일 2026 - 12 - 11 / 수정자 - 남궁인성 (학습·예측의 저장 경로를 MODEL_PATH로 통합)
def save_model(pipeline,signature):
    for name in ('frames','predictions','linear_frames','weekend_frames','flow_cache'):getattr(pipeline,name).clear()
    MODEL_PATH.parent.mkdir(parents=True,exist_ok=True)
    temporary=MODEL_PATH.with_name(MODEL_PATH.name+'.tmp')
    joblib.dump({'project_format':1,'signature':signature,'pipeline':pipeline},temporary,compress=3)
    temporary.replace(MODEL_PATH)
    return MODEL_PATH

def train_model():
    """저장된 모델을 재사용하지 않고 학습 원천으로 모델을 새로 생성합니다."""
    from .모델 import StrictMultistage1152,MultiConfig
    actual,at=load_actual();signature=model_signature()
    pipeline=StrictMultistage1152(actual,MultiConfig())
    pipeline.fit(end=at)
    path=save_model(pipeline,signature)
    return {'기준시각':str(at),'모델경로':str(path),'예측간격수':len(pipeline.config.horizons)}

def predict():
    from .모델 import StrictMultistage1152,MultiConfig,load_project_forecast
    actual,at=load_actual()
    quantities=actual['수량'].copy();recent=quantities.loc[at-pd.Timedelta(hours=167):at]
    filled=recent.interpolate(method='time',limit_area='inside')
    interpolated=int((recent.isna()&filled.notna()).sum());quantities.loc[filled.index]=filled
    cache=MODEL_PATH;signature=model_signature()
    try:saved=joblib.load(cache) if cache.exists() else None
    except Exception:saved=None
    legacy=(isinstance(saved,dict) and 'project_format' not in saved and
            isinstance(saved.get('pipeline'),StrictMultistage1152) and
            tuple(saved['pipeline'].config.horizons)==tuple(range(1,49)))
    if isinstance(saved,dict) and (saved.get('signature')==signature or legacy):
        pipeline=saved['pipeline'];pipeline.data=actual;reused=True
    else:
        pipeline=StrictMultistage1152(actual,MultiConfig());pipeline.fit(end=at);reused=False
    original_build=pipeline.build_frame
    def build(k,end=None):
        frame=original_build(k,end=end);fill_lags(frame,at,quantities,pipeline.is_rest);return frame
    pipeline.build_frame=build
    try:result=pipeline.forecast(at,weather_forecast=load_project_forecast())
    finally:del pipeline.build_frame
    result['발행시각']=now();result['보간입력시간수']=interpolated
    result['모델버전']=signature
    save_csv(result,DATA/'1152_48시간예측.csv')
    save_model(pipeline,signature)
    return {'기준시각':str(at),'예측행수':len(result),'모델재사용':reused,'보간입력시간수':interpolated}

def status(report):
    DATA.mkdir(parents=True,exist_ok=True);path=DATA/'갱신상태.json'
    temporary=path.with_name(path.name+'.tmp')
    temporary.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');temporary.replace(path)

def update_once():
    started=now();report={'시작시각':str(started),'상태':'갱신 중','단계':{}}
    status(report)
    jobs=[('현재수량',lambda:수량저장(현재수량받기())),
          ('과거수량',lambda:backfill(started.floor('h')-pd.Timedelta(hours=1))),
          ('날씨관측',observations),('날씨예보',lambda:날씨저장(예보받기(),예보=True)),('예측',predict)]
    for name,action in jobs:
        try:report['단계'][name]={'성공':True,'결과':str(action())}
        except Exception as error:report['단계'][name]={'성공':False,'오류유형':type(error).__name__}
        status(report)
    report['상태']='완료' if all(x['성공'] for x in report['단계'].values()) else '일부 실패'
    report['종료시각']=str(now());status(report);print(json.dumps(report,ensure_ascii=False),flush=True)
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--once',action='store_true')
    mode.add_argument('--predict-only',action='store_true',help='외부 API 없이 저장 데이터로만 예측')
    mode.add_argument('--train-only',action='store_true',help='기존 모델을 재사용하지 않고 학습하여 station_1152/model.joblib에 저장')
    args=parser.parse_args()
    if args.train_only:print(train_model(),flush=True);return
    if args.predict_only:print(predict(),flush=True);return
    while True:
        update_once()
        if args.once:break
        time.sleep(max(1,(now().floor('h')+pd.Timedelta(hours=1)-now()).total_seconds()))

if __name__=='__main__':main()
