# 작성일 2026 - 12 - 10
# 작성자 - Codex
"""direct48.Data.features와 동일한 43개 계산식. 운영 이력은 실제 최초 수집 시각도 확인합니다."""
import json
import numpy as np
import pandas as pd

from .collect import NotReady, TZ, TRIP_FIELDS
from .runtime import DATA, LIVE


def local(values):
    parsed = pd.to_datetime(values, errors='coerce')
    return parsed.dt.tz_localize(TZ) if parsed.dt.tz is None else parsed.dt.tz_convert(TZ)


def make_inputs(origin, stock, events, holidays, features):
    origin = pd.Timestamp(origin)
    if origin.tzinfo is None or origin != origin.floor('h'):
        raise ValueError('한국 시각 정시 원점이 필요합니다.')
    if origin not in stock.index or pd.isna(stock.loc[origin]):
        raise NotReady('예측 원점의 시간별 실제재고가 아직 없습니다.')
    def at(t):
        return float(stock.get(t, np.nan))
    base = {'current_inventory': at(origin)}
    for lag in [1, 2, 3, 24, 168]:
        base[f'stock_lag_{lag}'] = at(origin - pd.Timedelta(hours=lag))
    for window in [6, 24]:
        values = pd.Series([at(origin - pd.Timedelta(hours=i)) for i in range(window)])
        base[f'stock_mean_{window}'] = values.mean()
        base[f'stock_std_{window}'] = values.std()
    for kind, id_col, time_col in [('rental', 'RENT_ID', 'RENT_DT'), ('return', 'RTN_ID', 'RTN_DT')]:
        ids = pd.to_numeric(events[id_col], errors='coerce')
        times = local(events[time_col]).dt.floor('h')
        available = local(events['RTN_DT']) + pd.Timedelta(hours=1)
        if 'first_seen' in events:
            seen = local(events['first_seen'])
            available = pd.concat([available, seen], axis=1).max(axis=1)
        for lag in [1, 2, 3, 24, 168]:
            hour = origin - pd.Timedelta(hours=lag)
            base[f'{kind}_known_lag_{lag}'] = int(((ids == 2717) & (times == hour) & (available <= origin)).sum())
    def calendar(row, prefix, t):
        for name, value, period in [('hour', t.hour, 24), ('weekday', t.dayofweek, 7), ('month', t.month, 12)]:
            row[f'{prefix}{name}_sin'] = np.sin(2 * np.pi * value / period)
            row[f'{prefix}{name}_cos'] = np.cos(2 * np.pi * value / period)
        row[prefix + 'weekend'] = int(t.dayofweek >= 5)
    calendar(base, 'origin_', origin)
    rows = []
    for h in range(1, 49):
        target = origin + pd.Timedelta(hours=h)
        row = base.copy()
        calendar(row, 'target_', target)
        for name, shift in [('holiday', 0), ('before_holiday', 1), ('after_holiday', -1)]:
            row['target_' + name] = int(str((target + pd.Timedelta(days=shift)).date()) in holidays)
        row['horizon_hours'] = h
        for lag in [1, 3, 24]:
            row[f'stock_change_{lag}'] = base['current_inventory'] - at(origin - pd.Timedelta(hours=lag))
        row['target_previous_day_stock'] = at(target - pd.Timedelta(hours=24)) if h <= 24 else np.nan
        row['target_previous_week_stock'] = at(target - pd.Timedelta(hours=168))
        if set(row) != set(features):
            raise ValueError('モデル feature 정의와 입력 계산식이 다릅니다.')
        ordered = {k: row[k] for k in features}
        ordered['input_horizon_hours'] = ordered.pop('horizon_hours')
        rows.append(dict(station_id='2717', forecast_origin=origin.isoformat(), target_time=target.isoformat(), **ordered))
    return pd.DataFrame(rows)


def live_inputs(origin, features):
    inventory = json.loads((LIVE / 'inventory.json').read_text())
    history = pd.read_csv(DATA / 'history_hourly.csv')
    history = history.loc[history.station_id.astype(str) == '2717'].dropna(subset=['actual_inventory'])
    values = {pd.Timestamp(r['target_time']): r['actual_inventory'] for _, r in history.iterrows()}
    values.update({pd.Timestamp(r['time']): r['count'] for r in inventory})
    stock = pd.Series(values, dtype=float).sort_index()
    if origin not in stock.index:
        raise NotReady('현재 원점의 공식 시간별 재고가 미제공입니다.')
    # 8일 원본을 모두 확보해야 미수집 구간을 0건으로 오인하지 않습니다.
    records = []
    missing = []
    for hour in pd.date_range(origin - pd.Timedelta(hours=192), origin - pd.Timedelta(hours=1), freq='h'):
        path = LIVE / 'trips' / (hour.strftime('%Y%m%d%H') + '.json')
        if not path.exists():
            missing.append(hour)
            continue
        payload = json.loads(path.read_text())
        if not payload.get('complete'):
            missing.append(hour)
        else:
            records.extend(payload['rows'])
    if missing:
        raise NotReady(f'과거 대여이력 준비 중: {len(missing)}시간 미수집')
    events = pd.DataFrame(records, columns=TRIP_FIELDS + ['first_seen'])
    events = events.sort_values('first_seen').drop_duplicates(TRIP_FIELDS, keep='first')
    if not events.empty and not (local(events['first_seen']) <= origin).any():
        raise NotReady('최초 이력 수집 완료. 실제 도착 시각 이후의 다음 원점에서 예측합니다.')
    holidays = set(pd.read_csv(DATA / 'holidays.csv')['일자'].astype(str))
    if origin.year > 2026:
        raise NotReady('2027년 이후 공휴일 목록 확인이 필요합니다.')
    return make_inputs(origin, stock, events, holidays, features)
