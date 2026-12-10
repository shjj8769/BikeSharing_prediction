# 작성일 2026 - 12 - 10
# 작성자 - Codex
"""서울 API 전체 페이지 확인 후 2717 기록만 저장. 키·개인 속성은 저장하지 않습니다."""
import os
import re
import time
from pathlib import Path

import pandas as pd
import requests

from .runtime import DATA, LIVE, save_json

TZ = 'Asia/Seoul'
TRIP_FIELDS = ['BIKE_ID', 'RENT_DT', 'RENT_ID', 'RTN_DT', 'RTN_ID']


class NotReady(RuntimeError):
    pass


def load_env():
    root = DATA.parents[1]
    for path in [root / '대여소' / '.env', root / '.env']:
        if not path.exists():
            continue
        for line in path.read_text().splitlines():
            match = re.match(r'^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$', line)
            if match:
                value = match[2].strip()
                if value.startswith(('"', "'")):
                    value = value[1:value.find(value[0], 1)]
                else:
                    value = re.split(r'\s+#', value, maxsplit=1)[0].strip()
                if value:
                    os.environ.setdefault(match[1], value)
    return os.getenv('SEOUL_API_KEY') or os.getenv('SEOUL_OPEN_API_KEY')


class Seoul:
    def __init__(self, key=None, session=None):
        self.key = key or load_env()
        if not self.key:
            raise NotReady('서울 API 키가 없습니다. SEOUL_API_KEY를 설정하세요.')
        self.session = session or requests.Session()

    def pages(self, service, args=()):
        rows, total, seen = [], None, set()
        roots = {'bikeList': 'rentBikeStatus', 'bikeListHist': 'getStationListHist', 'tbCycleRentData': 'rentData'}
        for page in range(200):
            start = page * 1000 + 1
            url = f'http://openapi.seoul.go.kr:8088/{self.key}/json/{service}/{start}/{start + 999}'
            if args:
                url += '/' + '/'.join(map(str, args))
            payload = None
            for attempt in range(3):
                try:
                    response = self.session.get(url, timeout=(10, 30))
                    response.raise_for_status()
                    payload = response.json()
                    break
                except (requests.RequestException, ValueError):
                    if attempt == 2:
                        raise NotReady(f'{service}: 통신 실패') from None
                    time.sleep(1 + attempt)
            body = payload.get(roots[service], payload.get(service))
            if not isinstance(body, dict):
                code = payload.get('RESULT', {}).get('CODE', 'unknown')
                raise NotReady(f'{service}: 원본 미제공 또는 오류 ({code})')
            code = body.get('RESULT', {}).get('CODE')
            if code != 'INFO-000':
                raise NotReady(f'{service}: 원본 미제공 또는 오류 ({code})')
            chunk = body.get('row', [])
            expected = int(body.get('list_total_count', 0))
            if total is None:
                total = expected
            # bikeList의 total은 요청 페이지 크기일 수 있어 마지막 빈 페이지로도 완료 확인.
            if service == 'tbCycleRentData' and expected != total:
                raise NotReady('대여이력 수집 중 전체 건수가 바뀌었습니다.')
            if not chunk:
                if rows and (service != 'tbCycleRentData' or len(rows) == total):
                    return rows
                raise NotReady(f'{service}: 빈 응답/불완전 페이지')
            fingerprint = str(chunk)
            if fingerprint in seen:
                raise NotReady(f'{service}: 반복 페이지')
            seen.add(fingerprint)
            rows.extend(chunk)
            if service == 'tbCycleRentData':
                indexes = [int(r['RNUM']) for r in chunk if r.get('RNUM') is not None]
                if indexes and indexes != list(range(start, start + len(chunk))):
                    raise NotReady('대여이력 페이지 순서 오류')
                if len(rows) > total:
                    raise NotReady('대여이력 전체 건수 불일치')
                if len(rows) == total:
                    return rows
            elif len(chunk) < 1000:
                return rows
            time.sleep(.13)
        raise NotReady(f'{service}: 최대 페이지 초과')

    def inventory(self, hour=None):
        rows = self.pages('bikeListHist' if hour is not None else 'bikeList',
                          [hour.strftime('%Y%m%d%H')] if hour is not None else [])
        selected = [r for r in rows if r.get('stationId') == 'ST-2033'
                    or re.match(r'^0*2717\.', str(r.get('stationName', '')))]
        if len(selected) != 1:
            raise NotReady('2717 재고 기록을 고유하게 찾지 못했습니다.')
        row = selected[0]
        count = float(row['parkingBikeTotCnt'])
        if not pd.notna(count) or count < 0:
            raise NotReady('재고 수량 오류')
        now = pd.Timestamp.now(tz=TZ)
        return {'time': (hour if hour is not None else now).isoformat(), 'count': count,
                'collected_at': now.isoformat(), 'docks': int(row['rackTotCnt']),
                'lat': float(row['stationLatitude']), 'lon': float(row['stationLongitude']),
                'observation_time_basis': 'provider_hour' if hour is not None else 'request_time_proxy'}

    def trips(self, hour):
        import hashlib
        rows = self.pages('tbCycleRentData', [hour.strftime('%Y-%m-%d'), hour.hour])
        selected = []
        for row in rows:
            if not any(pd.to_numeric(row.get(k), errors='coerce') == 2717 for k in ['RENT_ID', 'RTN_ID']):
                continue
            # 아직 반납되지 않은 대여는 완료 이력 모델의 입력에서 제외.
            if pd.isna(pd.to_datetime(row.get('RTN_DT'), errors='coerce')):
                continue
            if pd.isna(pd.to_datetime(row.get('RENT_DT'), errors='coerce')):
                raise NotReady('대여이력의 대여 시각이 올바르지 않습니다.')
            item = {k: row.get(k, r'\N') for k in TRIP_FIELDS}
            # 자전거 ID는 원본을 남기지 않고 중복 제거에만 사용합니다.
            item['BIKE_ID'] = hashlib.sha256(str(item['BIKE_ID']).encode()).hexdigest()
            selected.append(item)
        return {'hour': hour.isoformat(), 'complete': True, 'source_rows': len(rows),
                'collected_at': pd.Timestamp.now(tz=TZ).isoformat(), 'rows': selected}


def needed_stock_hours(origin):
    # origin lag168과 target48의 전주값까지 포함합니다.
    offsets = {0, -1, -2, -3, -24, -168}
    offsets.update(range(-23, 1))
    offsets.update(range(-167, -119))
    offsets.update(range(-23, 1))
    return sorted(origin + pd.Timedelta(hours=h) for h in offsets)


def collect_cycle(origin, client, batch=192):
    import json
    LIVE.mkdir(parents=True, exist_ok=True)
    # 현재 수량은 이력/모델 준비가 늦어져도 별도로 제공.
    save_json(LIVE / 'now.json', client.inventory())
    inventories = []
    inventory_file = LIVE / 'inventory.json'
    if inventory_file.exists():
        inventories = json.loads(inventory_file.read_text())
    known = {r['time'] for r in inventories}
    count = 0
    for hour in sorted(needed_stock_hours(origin), reverse=True):
        if hour.isoformat() in known:
            continue
        try:
            inventories.append(client.inventory(hour))
            save_json(inventory_file, inventories)
        except NotReady:
            pass
        count += 1
        if count >= batch:
            break
    # 넉넉한 8일 조회 구간. 대여 시작 기준 조회라면 긴 이용의 경계 영향이 있을 수 있습니다.
    hours = pd.date_range(origin - pd.Timedelta(hours=192), origin - pd.Timedelta(hours=1), freq='h')
    pending = []
    for hour in reversed(hours):
        path = LIVE / 'trips' / (hour.strftime('%Y%m%d%H') + '.json')
        if path.exists():
            saved = json.loads(path.read_text())
            # 마지막 24시간은 늦게 도착하는 완료 이력을 반영하기 위해 재조회.
            age = pd.Timestamp.now(tz=TZ) - pd.Timestamp(saved['collected_at'])
            if saved.get('complete') and (hour < origin - pd.Timedelta(hours=24) or age < pd.Timedelta(hours=1)):
                continue
        pending.append((hour, path))
    completed = 0
    failures = []
    def priority(pair):
        hour, path = pair
        if not path.exists():
            return (0, -hour.timestamp())
        return (1, pd.Timestamp(json.loads(path.read_text())['collected_at']).timestamp())
    pending.sort(key=priority)
    for hour, path in pending[:batch]:
        old = json.loads(path.read_text()) if path.exists() else None
        try:
            fresh = client.trips(hour)
        except NotReady as exc:
            failures.append({'hour': hour.isoformat(), 'message': str(exc)})
            continue
        first_seen = {tuple(str(r[k]) for k in TRIP_FIELDS): r.get('first_seen', old['collected_at'])
                      for r in old['rows']} if old else {}
        # 응답에서 일시적으로 빠진 완료 이력도 기존 기록을 유지.
        merged = {tuple(str(r[k]) for k in TRIP_FIELDS): r for r in old['rows']} if old else {}
        for row in fresh['rows']:
            key = tuple(str(row[k]) for k in TRIP_FIELDS)
            row['first_seen'] = first_seen.get(key, fresh['collected_at'])
            merged[key] = row
        fresh['rows'] = list(merged.values())
        save_json(path, fresh)
        completed += 1
    return {'trip_hours_pending': max(0, len(pending) - completed), 'trip_hours_collected': completed, 'collection_failures': failures[:5]}
