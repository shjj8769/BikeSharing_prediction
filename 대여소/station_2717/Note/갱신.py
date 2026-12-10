# 작성일 2026 - 12 - 10
# 작성자 - Codex
"""2717 수집 → 입력 → 모델 예측. python -m station_2717.Note.갱신 [--반복]."""
import argparse
import json
import logging
import time

import pandas as pd
from filelock import FileLock, Timeout

from .collect import Seoul, NotReady, collect_cycle, TZ
from .features import live_inputs
from .runtime import DATA, LIVE, save_csv, save_json
from .모델저장소 import ModelStore

logger = logging.getLogger(__name__)


def cycle(store=None, client=None, batch=192):
    LIVE.mkdir(parents=True, exist_ok=True)
    status_file = LIVE / 'status.json'
    previous = json.loads(status_file.read_text()) if status_file.exists() else {}
    origin = pd.Timestamp.now(tz=TZ).floor('h') - pd.Timedelta(hours=1)
    status = {'state': 'updating', 'attempted_at': pd.Timestamp.now(tz=TZ).isoformat(),
              'requested_origin': origin.isoformat(), 'last_success': previous.get('last_success'),
              'forecast_origin': previous.get('forecast_origin')}
    save_json(status_file, status)
    try:
        client = client or Seoul()
        status.update(collect_cycle(origin, client, batch))
        store = store or ModelStore(DATA / '2717_모델저장소.joblib')
        inputs = live_inputs(origin, store.data['features'])
        # 새 입력도 임시 파일을 완성한 뒤 교체.
        input_file = LIVE / 'model_inputs_48h.csv'
        save_csv(input_file, inputs)
        detail = store.predict(input_file, origin)
        for col in ['actual_inventory', 'inventory_error']:
            detail[col] = float('nan')
        detail['data_mode'] = 'live_inputs_forecast'
        save_csv(LIVE / 'forecast_48h.csv', detail)
        status.update(state='ok', last_success=pd.Timestamp.now(tz=TZ).isoformat(),
                      forecast_origin=origin.isoformat(), message='48시간 예측 갱신 완료')
    except NotReady as exc:
        status.update(state='waiting_for_data', message=str(exc))
    except Exception as exc:
        # requests 예외에 포함될 수 있는 키/URL을 응답이나 로그에 노출하지 않음.
        status.update(state='error', message='갱신 실패: ' + type(exc).__name__)
        logger.error('2717 갱신 실패 (%s)', type(exc).__name__)
    save_json(status_file, status)
    return status


def run(repeat=False, batch=192):
    LIVE.mkdir(parents=True, exist_ok=True)
    # 서버 다중 worker/수동 실행이 겹쳐도 한 수집기만 실행.
    try:
        with FileLock(str(LIVE / 'update.lock'), timeout=-1 if repeat else 0):
            store = None
            while True:
                if store is None:
                    try:
                        store = ModelStore(DATA / '2717_모델저장소.joblib')
                    except Exception:
                        pass
                status = cycle(store=store, batch=batch)
                print(json.dumps(status, ensure_ascii=False), flush=True)
                if not repeat:
                    return status
                # 시작 즉시 한 번, 이후 한국 시각 매시간 10분. 긴 수집은 중복 실행하지 않음.
                now = pd.Timestamp.now(tz=TZ)
                next_run = now.floor('h') + pd.Timedelta(minutes=10)
                if next_run <= now:
                    next_run += pd.Timedelta(hours=1)
                time.sleep(max(1, (next_run - now).total_seconds()))
    except Timeout:
        return {'state': 'already_running'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--반복', action='store_true')
    parser.add_argument('--batch', type=int, default=192, help='회당 과거 자료 수집 시간 수 (1~192)')
    args = parser.parse_args()
    if not 1 <= args.batch <= 192:
        parser.error('--batch는 1~192 사이여야 합니다.')
    run(args.반복, args.batch)
