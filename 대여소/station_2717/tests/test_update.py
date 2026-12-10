# 작성일 2026 - 12 - 10
# 작성자 - Codex
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi import FastAPI
from fastapi.testclient import TestClient

from station_2717 import api
from station_2717.Note import features, collect
from station_2717.Note import 갱신 as update


class PageSession:
    def __init__(self, payloads):
        self.payloads = iter(payloads)

    def get(self, *args, **kwargs):
        payload = next(self.payloads)
        class Response:
            def raise_for_status(self):
                pass
            def json(self):
                return payload
        return Response()


class UpdateTests(unittest.TestCase):
    def test_missing_api_data_is_not_zero_events(self):
        client = collect.Seoul('test', PageSession([{'RESULT': {'CODE': 'INFO-200'}}]))
        with self.assertRaises(collect.NotReady):
            client.trips(pd.Timestamp('2026-12-10 18:00', tz='Asia/Seoul'))

    def test_unfinished_trip_is_not_a_completed_event(self):
        payload = {'rentData': {'RESULT': {'CODE': 'INFO-000'}, 'list_total_count': 1,
                               'row': [{'RNUM': 1, 'RENT_ID': '2717', 'RENT_DT': '2026-12-10 18:00', 'BIKE_ID': 'bike'}]}}
        client = collect.Seoul('test', PageSession([payload]))
        result = client.trips(pd.Timestamp('2026-12-10 18:00', tz='Asia/Seoul'))
        self.assertTrue(result['complete'])
        self.assertEqual(result['rows'], [])

    def test_repeated_trip_page_rejected(self):
        rows = [{'RNUM': i} for i in range(1, 1001)]
        payload = {'rentData': {'RESULT': {'CODE': 'INFO-000'}, 'list_total_count': 2000, 'row': rows}}
        client = collect.Seoul('test', PageSession([payload, payload]))
        with patch.object(collect.time, 'sleep'), self.assertRaises(collect.NotReady):
            client.pages('tbCycleRentData')

    def test_collection_failure_keeps_previous_forecast(self):
        with tempfile.TemporaryDirectory() as folder:
            live = Path(folder)
            forecast = live / 'forecast_48h.csv'
            forecast.write_text('last good result')
            with patch.object(update, 'LIVE', live), patch.object(update, 'collect_cycle', side_effect=collect.NotReady('미제공')):
                status = update.cycle(client=object())
            self.assertEqual(status['state'], 'waiting_for_data')
            self.assertEqual(forecast.read_text(), 'last good result')

    def test_live_forecast_success_and_api(self):
        original = pd.read_csv(api.DATA / 'forecast_48h.csv')
        class Store:
            data = {'features': []}
            def predict(self, *args):
                return original.copy()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            live = root / 'live'
            with patch.object(update, 'LIVE', live), patch.object(update, 'collect_cycle', return_value={}), patch.object(update, 'live_inputs', return_value=pd.DataFrame()):
                result = update.cycle(store=Store(), client=object())
            self.assertEqual(result['state'], 'ok')
            self.assertTrue((live / 'forecast_48h.csv').exists())
            app = FastAPI()
            app.include_router(api.router, prefix='/2717')
            with patch.object(api, 'DATA', root), TestClient(app) as client:
                reply = client.get('/2717/prediction')
                self.assertEqual(reply.status_code, 200, reply.text)
                self.assertEqual(reply.json()['data_mode'], 'live_inputs_forecast')
                self.assertIsNone(reply.json()['items'][0]['actual_count'])
                self.assertEqual(len(reply.json()['items']), 48)

    def test_first_seen_excludes_late_arrivals(self):
        origin = pd.Timestamp('2026-12-08 20:00', tz='Asia/Seoul')
        stock = pd.Series(20., index=pd.date_range(origin-pd.Timedelta(hours=192), origin, freq='h'))
        frame = pd.read_csv(api.DATA / 'model_inputs_48h.csv')
        names = [c for c in frame if c not in ['station_id', 'forecast_origin', 'target_time']]
        names = ['horizon_hours' if c == 'input_horizon_hours' else c for c in names]
        events = pd.DataFrame([{'RENT_ID': 2717, 'RTN_ID': 2717,
                                'RENT_DT': '2026-12-08 17:00', 'RTN_DT': '2026-12-08 18:00',
                                'first_seen': '2026-12-08T21:00:00+09:00'}])
        result = features.make_inputs(origin, stock, events, set(), names)
        self.assertEqual(result.rental_known_lag_3.iloc[0], 0)
        self.assertEqual(result.return_known_lag_2.iloc[0], 0)
        events['first_seen'] = '2026-12-08T19:00:00+09:00'
        result = features.make_inputs(origin, stock, events, set(), names)
        self.assertEqual(result.rental_known_lag_3.iloc[0], 1)
        self.assertEqual(result.return_known_lag_2.iloc[0], 1)
        self.assertTrue(result.loc[result.input_horizon_hours > 24, 'target_previous_day_stock'].isna().all())
        self.assertEqual(result.stock_std_24.iloc[0], 0)


if __name__ == '__main__':
    unittest.main()
