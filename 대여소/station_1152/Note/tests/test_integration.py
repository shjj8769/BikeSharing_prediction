# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
from pathlib import Path
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock
import pandas as pd
import requests
from fastapi.testclient import TestClient

sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
import main
from station_1152 import api
from station_1152.Note import 공통설정 as config,날씨_API as weather,대여소_API as stock,갱신 as worker

class Contracts(unittest.TestCase):
    def test_shared_server_has_both_stations(self):
        with patch.dict(os.environ,{'AUTO_UPDATE':'0'}),TestClient(main.app) as client:
            schema=client.get('/openapi.json').json()
            for number in (1152,2728):
                for endpoint in ('now','history','prediction'):self.assertIn(f'/{number}/{endpoint}',schema['paths'])
            self.assertEqual(client.get('/health').status_code,200)

    def test_api_shapes_match_shared_project(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(api,'DATA',Path(tmp)),patch.dict(os.environ,{'AUTO_UPDATE':'0'}):
            root=Path(tmp)
            pd.DataFrame([{'대여소번호':1152,'일시':'2026-12-09 20:00','대여가능수량':12,'거치대수':36}]).to_csv(root/'1152_실시간_관측.csv',index=False)
            pd.DataFrame([{'기준시각':'2026-12-09 20:00','목표시각':'2026-12-09 21:00','몇시간뒤':1,'종류':'평일','예측대수':None}]).to_csv(root/'1152_48시간예측.csv',index=False)
            with TestClient(main.app) as client:
                current=client.get('/1152/now').json()
                self.assertEqual(current['station'],1152);self.assertEqual(current['docks'],36)
                self.assertTrue({'time','count','lat','lon','name'}<=current.keys())
                self.assertEqual(len(client.get('/1152/history').json()['items']),1)
                self.assertEqual(client.get('/1152/history?hours=0').status_code,422)
                result=client.get('/1152/prediction').json()
                self.assertFalse(result['snapshot']);self.assertIsNone(result['items'][0]['count'])
                self.assertTrue({'time','hours_ahead','day_type','model','count'}<=result['items'][0].keys())

    def test_missing_cache_is_404(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(api,'DATA',Path(tmp)),patch.dict(os.environ,{'AUTO_UPDATE':'0'}),TestClient(main.app) as client:
            self.assertEqual(client.get('/1152/now').status_code,404)
            self.assertEqual(client.get('/1152/prediction').status_code,404)

    def test_shared_lifespan_stops_both_workers(self):
        processes=[MagicMock(),MagicMock()]
        for p in processes:p.poll.return_value=None
        with patch.dict(os.environ,{'AUTO_UPDATE':'1'}),patch.object(main,'station_2728_update',return_value=processes[0]),patch.object(main,'station_1152_update',return_value=processes[1]):
            with TestClient(main.app):pass
        for p in processes:p.terminate.assert_called_once();p.wait.assert_called_once_with(timeout=10)

    def test_startup_failure_cleans_already_started_worker(self):
        process=MagicMock();process.poll.return_value=None
        with patch.dict(os.environ,{'AUTO_UPDATE':'1'}),patch.object(main,'station_2728_update',return_value=process),patch.object(main,'station_1152_update',side_effect=RuntimeError('start failed')):
            with self.assertRaises(RuntimeError):
                with TestClient(main.app):pass
        process.terminate.assert_called_once()

    def test_forecast_uses_authkey_and_preserves_parameters(self):
        payload=json.dumps({'response':{'header':{'resultCode':'00'},'body':{'items':{'item':[
            {'fcstDate':'20261209','fcstTime':'2100','category':'PCP','fcstValue':'1mm 미만'},
            {'fcstDate':'20261209','fcstTime':'2100','category':'SNO','fcstValue':'1cm'}]}}}})
        with patch.object(weather,'now',return_value=pd.Timestamp('2026-12-09 20:45')),patch.object(weather,'setting',return_value='fixture') as key,patch.object(weather,'_get',return_value=payload) as request:
            result=weather.예보받기('2026-12-09 20:00',1)
        key.assert_called_once_with('KMA_API_KEY')
        self.assertEqual(request.call_args.args[1],{'authKey':'fixture','dataType':'JSON','pageNo':1,'numOfRows':2000,'base_date':'20261209','base_time':'2000','nx':58,'ny':126})
        self.assertIn('/api/typ02/openApi/VilageFcstInfoService_2.0/getVilageFcst',request.call_args.args[0])
        self.assertTrue(pd.isna(result.iloc[0]['시간강수량(mm)']))
        self.assertTrue(pd.isna(result.iloc[0]['적설깊이(cm)']))
        self.assertEqual(result.iloc[0]['발표시각'],pd.Timestamp('2026-12-09 20:45'))

    def test_precipitation_ranges_are_not_invented_numbers(self):
        self.assertEqual(weather.수치('강수없음'),0)
        self.assertEqual(weather.수치('1.5mm'),1.5)
        self.assertTrue(pd.isna(weather.수치('1mm 미만')))
        self.assertTrue(pd.isna(weather.수치('1~4mm')))

    def test_observation_columns_and_snow_station(self):
        aws='# YYMMDDHHMI STN TA WS RN_HR1 HM\n202612092000 404 3.0 2.0 0.0 60'
        snow='# YYMMDDHHMI STN SD_TOT\n202612092000 108 1.5'
        with patch.object(weather,'now',return_value=pd.Timestamp('2026-12-09 21:00')),patch.object(weather,'_get',side_effect=[aws,snow]):
            frame=weather.관측받기('2026-12-09 20:00','2026-12-09 20:00','fixture')
        self.assertEqual(frame.iloc[0]['기온'],3)
        self.assertEqual(frame.iloc[0]['적설깊이(cm)'],1.5)
        self.assertEqual(frame.iloc[0]['적설관측지점'],108)

    def test_history_timestamp_mismatch_is_not_a_real_hour(self):
        rows=[{'stationId':'ST-1064','stationDt':'2026120919','parkingBikeTotCnt':'12'}]
        with patch.object(stock,'_request',side_effect=[(rows,False),([],True)]):
            frame=stock.과거수량받기('2026-12-09 20:00','2026-12-09 20:00','fixture')
        self.assertTrue(frame.empty)

    def test_request_errors_do_not_expose_key(self):
        session=MagicMock();session.get.side_effect=requests.ConnectionError('authKey=PRIVATE')
        with self.assertRaises(config.APIError) as caught:weather._get('https://example',{},session)
        self.assertNotIn('PRIVATE',str(caught.exception))

    def test_offhour_raw_sample_is_not_hourly_truth(self):
        at=pd.Timestamp('2026-12-09 20:34')
        frame=pd.DataFrame([{'일시':at,'시간슬롯':at.floor('h'),'대여소번호':1152,'대여가능수량':12,'정시표본':False,'출처':'fixture'}])
        with tempfile.TemporaryDirectory() as tmp,patch.object(stock,'DATA',Path(tmp)):
            stock.수량저장(frame)
            self.assertFalse((Path(tmp)/'1152_실시간_관측.csv').exists())
            self.assertTrue((Path(tmp)/'1152_재고_원시표본.csv').exists())

    def test_legacy_hourly_rows_survive_new_append(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'stock.csv'
            pd.DataFrame([{'시간슬롯':'2026-12-09 20:00','대여소번호':1152,'대여가능수량':10}]).to_csv(path,index=False)
            config.save_csv(pd.DataFrame([{'일시':'2026-12-09 21:00','시간슬롯':'2026-12-09 21:00','대여소번호':1152,'대여가능수량':12}]),path,['일시','대여소번호'])
            self.assertEqual(len(pd.read_csv(path)),2)
            self.assertEqual(pd.read_csv(path)['일시'].notna().sum(),2)

    def test_interpolated_inputs_do_not_change_labels(self):
        at=pd.Timestamp('2026-12-09 20:00')
        quantities=pd.Series([10,15,20],index=pd.date_range(at-pd.Timedelta(hours=2),at,freq='h'))
        frame=pd.DataFrame({'k':[1],'y':[float('nan')],'빠짐정답':[float('nan')]},index=[at])
        worker.fill_lags(frame,at,quantities,lambda times:pd.DatetimeIndex(times).day_of_week>=5)
        self.assertEqual(frame.at[at,'변화1'],5);self.assertTrue(pd.isna(frame.at[at,'y']))
        self.assertTrue(pd.isna(frame.at[at,'빠짐정답']))

if __name__=='__main__':unittest.main()
