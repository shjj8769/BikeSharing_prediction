# 작성일 2026 - 12 - 10
# 작성자 - 양태건
"""저장된 2717 모델을 불러 48시간 예측 CSV를 만듭니다. 재학습/수집 없음."""
from pathlib import Path
import argparse
import numpy as np
import pandas as pd
if __package__:
 from .모델저장소 import ModelStore,local,MODEL_FILE
else:
 from 모델저장소 import ModelStore,local,MODEL_FILE

FOLDER=Path(__file__).resolve().parents[3]/'Data'/'2717'

def 앱예측(지금=None,입력파일=None,저장소경로=None,저장소=None):
 store=저장소 if 저장소 is not None else ModelStore(저장소경로);detail=store.predict(입력파일 or FOLDER/'model_inputs_48h.csv',지금);targets=pd.to_datetime(detail.target_time,utc=True).dt.tz_convert('Asia/Seoul')
 holiday_file=FOLDER/'holidays.csv';holidays=set(pd.read_csv(holiday_file)['일자'].astype(str)) if holiday_file.exists() else set()
 off=(targets.dt.dayofweek>=5)|targets.dt.strftime('%Y-%m-%d').isin(holidays)
 app=pd.DataFrame({'기준시각':detail.forecast_origin,'시각':detail.target_time,'몇시간뒤':detail.horizon_hours,'종류':np.where(off,'주말','평일'),'모델':detail.horizon_hours.astype(str)+'시간 뒤 / '+detail.selected_configuration,'예측대수':detail.predicted_inventory})
 # 종류 is a display category (weekends and holidays), not separate training models.
 return app

def main():
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--origin');parser.add_argument('--inputs',type=Path,default=FOLDER/'model_inputs_48h.csv');parser.add_argument('--models',type=Path,default=MODEL_FILE);parser.add_argument('--out',type=Path,default=FOLDER/'2717_2026_48시간예측.csv');a=parser.parse_args()
 result=앱예측(a.origin,a.inputs,a.models);a.out.parent.mkdir(parents=True,exist_ok=True);result.to_csv(a.out,index=False,encoding='utf-8-sig');print(f'저장: {a.out} / 기준 {result.기준시각.iloc[0]} / {len(result)}행')
if __name__=='__main__':main()
