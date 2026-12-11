# 작성일 2026 - 12 - 10
# 작성자 - 양태건
"""2717 저장된 직접48시간 모델 추론. 학습이나 API 호출을 수행하지 않습니다."""
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd

FOLDER=Path(__file__).resolve().parents[3]/'Data'/'2717'
MODEL_FILE=Path(__file__).resolve().parent.parent/'2717_모델저장소.joblib'
TZ='Asia/Seoul'

def local(value):
 t=pd.Timestamp(value)
 return t.tz_localize(TZ) if t.tzinfo is None else t.tz_convert(TZ)

def base_predict(c,x):
 p=c['model'].predict(x[c['features']])
 if c['correction_kind']=='oof_mean_bias':p=p+c['bias']
 elif c['correction_kind']=='oof_residual_model':
  z=x[c['features']].copy();z['base_prediction']=p;p=p+c['correction_model'].predict(z)
 return np.maximum(p,0)

class ModelStore:
 def __init__(self,path=None):
  self.path=Path(path or MODEL_FILE);self.data=joblib.load(self.path)
  if self.data.get('format_version')!=1 or self.data.get('station_id')!='2717':raise ValueError('지원하지 않는 모델 저장소')
 def inputs(self,path,origin=None):
  frame=pd.read_csv(path,dtype={'station_id':'str'},float_precision='round_trip')
  expected={'station_id','forecast_origin','target_time'}|set(self.data['features'])-{'horizon_hours'}|{'input_horizon_hours'}
  if set(frame)!=expected:raise ValueError('입력 컬럼 불일치: 누락='+str(sorted(expected-set(frame)))+' / 추가='+str(sorted(set(frame)-expected)))
  if len(frame)!=48 or not frame.station_id.eq('2717').all():raise ValueError('2717의 1~48시간 입력 48행이 필요합니다')
  frame['forecast_origin']=pd.to_datetime(frame.forecast_origin,utc=True).dt.tz_convert(TZ);frame['target_time']=pd.to_datetime(frame.target_time,utc=True).dt.tz_convert(TZ)
  if frame.forecast_origin.nunique()!=1:raise ValueError('예측 기준 시각은 하나여야 합니다')
  actual_origin=frame.forecast_origin.iloc[0]
  if origin is not None and local(origin)!=actual_origin:raise ValueError('요청한 기준 시각과 입력의 기준 시각이 다릅니다. 새 기준 시각의 43개 입력을 준비하세요')
  if actual_origin!=actual_origin.floor('h'):raise ValueError('예측 기준 시각은 정시여야 합니다')
  numeric=[c for c in frame if c not in ['station_id','forecast_origin','target_time']]
  for col in numeric:frame[col]=pd.to_numeric(frame[col],errors='raise')
  if np.isinf(frame[numeric].to_numpy(dtype=float)).any():raise ValueError('입력에 무한대가 있습니다')
  if set(frame.input_horizon_hours)!=set(range(1,49)) or frame.input_horizon_hours.duplicated().any():raise ValueError('예측 거리는 중복 없이 1~48이어야 합니다')
  frame=frame.sort_values('input_horizon_hours').reset_index(drop=True)
  if not (frame.target_time==actual_origin+pd.to_timedelta(frame.input_horizon_hours,unit='h')).all():raise ValueError('대상 시각과 예측 거리 불일치')
  stock=frame.current_inventory
  if not np.isfinite(stock).all() or stock.nunique()!=1 or stock.iloc[0]<0:raise ValueError('동일한 원점 실제재고(0 이상)가 필요합니다')
  if frame.loc[frame.input_horizon_hours>24,'target_previous_day_stock'].notna().any():raise ValueError('24시간 초과 예측에 미래 전일 재고를 넣을 수 없습니다')
  return frame.rename(columns={'input_horizon_hours':'horizon_hours'}),actual_origin
 def predict(self,path,origin=None):
  frame,origin=self.inputs(path,origin);rows=[];rental_sum=0.;return_sum=0.;current=float(frame.current_inventory.iloc[0])
  for _,r in frame.iterrows():
   h=int(r.horizon_hours);x=r[self.data['features']].to_frame().T.astype(float);p={k:float(base_predict(self.data['models'][k][h],x)[0]) for k in ['inventory','rental','return']};rental_sum+=p['rental'];return_sum+=p['return'];net=max(0,current+return_sum-rental_sum);strategy=self.data['strategies'][h]
   if strategy=='A_direct':final=p['inventory']
   elif strategy=='B_direct_flow_sum':final=net
   elif strategy=='Current_stock':final=current
   elif strategy.startswith('Blend_A_'):
    weight=float(strategy.removeprefix('Blend_A_'));final=weight*p['inventory']+(1-weight)*net
   else:raise ValueError('지원하지 않는 예측 전략: '+strategy)
   rows.append({'station_id':'2717','forecast_origin':origin.isoformat(),'target_time':r.target_time.isoformat(),'interval_start':(r.target_time-pd.Timedelta(hours=1)).isoformat(),'interval_end':r.target_time.isoformat(),'horizon_hours':h,'predicted_inventory':int(np.rint(final)),'predicted_inventory_raw':final,'predicted_rentals':int(np.rint(p['rental'])),'predicted_rentals_raw':p['rental'],'predicted_returns':int(np.rint(p['return'])),'predicted_returns_raw':p['return'],'selected_configuration':strategy,'model_version':self.data['model_version'],'data_mode':'provided_inputs_forecast'})
  return pd.DataFrame(rows)

def 켜기(path=None):return ModelStore(path)
