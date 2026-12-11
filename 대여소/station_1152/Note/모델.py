# 작성일 2026 - 12 - 10
# 작성자 - 남궁인성
from .공통설정 import DATA
"""1152 대여·반납·수량·오차의 시간순 다단계 모델."""
from pathlib import Path
from dataclasses import dataclass
from IPython.display import display
import warnings
import numpy as np
import pandas as pd
import holidays
from sklearn.base import clone
from sklearn.pipeline import make_pipeline
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import (VotingRegressor, RandomForestRegressor,
    ExtraTreesRegressor, GradientBoostingRegressor, HistGradientBoostingRegressor)
from sklearn.neural_network import MLPRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.exceptions import ConvergenceWarning
from lightgbm import LGBMRegressor, LGBMClassifier
from xgboost import XGBRegressor
from threadpoolctl import threadpool_limits

WEATHER = ['기온', '체감온도', '시간강수량(mm)', '적설깊이(cm)', '풍속(m/s)', '상대습도(%)']
COMMON = ['시간_sin', '시간_cos'] + [f'{q}분기' for q in range(1, 5)]
WEEKDAY_BASE = COMMON + [f'요일_{d}' for d in '월화수목금'] + WEATHER + [
    '출근전_강수', '출근길_강수', '퇴근전_강수', '퇴근길_강수']
REST_BASE = COMMON + ['요일_토', '요일_일', '공휴일'] + WEATHER + ['오전_강수', '오후_강수']
ADDED13 = ['예측_대여', '예측_반납', 'ŷ', '지금_수량', '변화1', '변화3',
    '지금_오차', '최근24_오차', '최근7일_오차', '어제_오차', '어제_수량', '합_대여', '합_반납']
ADDED14 = ['지금_6', '지금_12', '수량_7일전', '오차_7일전', '변화_어제',
    '최대24', '최소24', '평균7일', '지금_쉬는날', '전날_쉬는날', '다음날_쉬는날', '비_사이', '시', 'k']
DROP3 = ['최근7일_빠짐', '빠진뒤_시간', '같은시간_빠짐']
STAGE7_COMMON = ['p', '하루오차', '7일오차', '같은종류오차', '하루수량',
    '7일수량', '하루변화', '하루Ek', '7일Ek', 'ŷ차이']
ERROR_HORIZONS = [1, 2, 3, 4, 6, 9, 12, 24, 36, 48]


@dataclass
class MultiConfig:
    horizons: tuple = tuple(range(1, 49))
    trees: int = 40
    max_fit_rows: int = 4000
    min_rows: int = 40
    online_alpha: float = 15.
    db_neighbors: int = 20
    db_min_rows: int = 40
    seed: int = 42


def _read_csv(path):
    for enc in ('utf-8-sig', 'cp949'):
        try:
            return pd.read_csv(path, encoding=enc, low_memory=False)
        except UnicodeDecodeError:
            continue
    raise ValueError(f'CSV 인코딩 확인 필요: {path}')


def _local_time(values):
    z = pd.to_datetime(values, errors='raise')
    if isinstance(z, pd.Series):
        return z.dt.tz_convert('Asia/Seoul').dt.tz_localize(None) if z.dt.tz is not None else z
    return z.tz_convert('Asia/Seoul').tz_localize(None) if z.tz is not None else z


def load_multistage_data(root=None, extra_closed_days=()):
    """Missing observations remain missing; no zero labels outside log coverage."""
    if root is None:
        root = next(p for p in (Path('Data'), Path('../Data')) if p.is_dir())
    root = Path(root)
    blocks = []
    for name in ('학습용_2023_2024_날씨.csv', '평가용_2025_날씨.csv'):
        d = _read_csv(root / '1152_예측학습' / name)
        d.index = _local_time(d.pop('일시'))
        blocks.append(d)
    hist = pd.concat(blocks).sort_index()
    if not hist.index.is_unique:
        raise ValueError('학습자료에 중복 시각이 있습니다.')
    y = pd.to_numeric(hist['대여가능수량'], errors='raise')
    test_path = root / '1152_예측학습/공휴일제외/평가용_2026_날씨_공휴일제외.csv'
    test = _read_csv(test_path)
    test.index = _local_time(test.pop('일시'))
    y = pd.concat([y, test['대여가능수량']]).sort_index()
    api = root / 'api/7stations_recent7days.csv'
    if api.exists():
        a = _read_csv(api)
        a = a.loc[a['대여소번호'].eq(1152)].copy()
        a.index = _local_time(a['일시'])
        if not a.index.is_unique:
            raise ValueError('API 재고에 중복 시각이 있습니다.')
        y = a['대여가능수량'].combine_first(y)
    index = pd.date_range('2022-06-01', max(y.index.max(), pd.Timestamp('2025-12-31 23:00')), freq='h')
    data = pd.DataFrame(index=index)
    data.index.name = '일시'
    data['수량'] = y.reindex(index)
    aliases = {'강수량': '시간강수량(mm)', '풍속': '풍속(m/s)', '습도': '상대습도(%)'}
    for col in WEATHER:
        original = next((a for a, b in aliases.items() if b == col), col)
        data[col] = pd.to_numeric(hist[original], errors='coerce').reindex(index) if original in hist else np.nan
    # Include the original holiday rows; do not train only on the old holiday-excluded CSVs.
    aws_aliases = {'기온(°C)': '기온', '강수량(mm)': '시간강수량(mm)',
        '풍속(m/s)': '풍속(m/s)', '습도(%)': '상대습도(%)'}
    for path in sorted((root / '강수량').glob('*.csv')):
        w = _read_csv(path)
        if '일시' not in w:
            continue
        if '지점' in w:
            w = w.loc[pd.to_numeric(w['지점'], errors='coerce').eq(404)].copy()
        w.index = _local_time(w['일시'])
        w = w.loc[~w.index.duplicated(keep='last')]
        for old, new in aws_aliases.items():
            if old in w:
                values = pd.to_numeric(w[old], errors='coerce').reindex(index)
                data[new] = data[new].combine_first(values)
    coverage = []
    for label, pattern, dtcol, station_col in (
        ('대여수', '대여_1152*', '대여일시', '대여 대여소번호'),
        ('반납수', '반납_1152*', '반납일시', '반납대여소번호')):
        path = next(root.glob(pattern))
        events = _read_csv(path)
        events = events.loc[pd.to_numeric(events[station_col], errors='coerce').eq(1152)]
        dates = _local_time(events[dtcol]).dt.floor('h')
        counts = dates.value_counts().sort_index()
        # Raw exports cover full calendar months between their first and last record.
        lo = dates.min().to_period('M').start_time
        hi = dates.max().to_period('M').end_time.floor('h')
        months = dates.dt.to_period('M').unique()
        covered = data.index.to_series().between(lo, hi) & data.index.to_period('M').isin(months)
        data[label] = np.nan
        data.loc[covered, label] = counts.reindex(data.index[covered], fill_value=0).to_numpy()
        coverage.append({'자료': label, '시작': lo, '끝': hi, '건수': len(events)})
    kr = holidays.country_holidays('KR', years=range(2022, 2028), observed=True)
    closed = set(pd.Timestamp(x).normalize() for x in extra_closed_days)
    data['공휴일'] = data.index.normalize().isin(pd.to_datetime(list(kr)))
    data['회사휴무'] = data.index.normalize().isin(closed)
    data['쉬는날'] = (data.index.day_of_week >= 5) | data['공휴일'] | data['회사휴무']
    assert data.loc['2026-07-01':, ['대여수', '반납수']].isna().all().all()
    data.attrs['coverage'] = coverage
    data.attrs['extra_closed_days'] = tuple(extra_closed_days)
    return data


class OnlineRidge:
    """Rank-one updates equal a ridge refit over all matured rows, no future labels."""
    def __init__(self, size, alpha=15.):
        self.inverse = np.eye(size + 1) / alpha
        self.coef = np.zeros(size + 1)
        self.n = 0

    @staticmethod
    def vector(x):
        return np.r_[1., np.nan_to_num(np.asarray(x, float), nan=0., posinf=0., neginf=0.) / 30.]

    def update(self, x, y, weight=1.):
        if not np.isfinite(y):
            return
        z = self.vector(x)
        v = self.inverse @ z
        gain = v / (1. / weight + z @ v)
        self.coef += gain * (y - z @ self.coef)
        self.inverse -= np.outer(gain, v)
        self.n += 1

    def predict(self, x):
        return float(self.vector(x) @ self.coef) if self.n >= 8 else 0.


def delayed_ridge(x, labels, targets, groups, alpha=15., label_weights=None, eligible=None):
    """At origin t, add only archived samples with target <= t, then predict."""
    xa = x.to_numpy(float)
    labels = np.asarray(labels, float)
    targets = pd.DatetimeIndex(targets)
    groups = np.asarray(groups)
    result = np.zeros(len(x))
    states = {}
    head = 0
    if eligible is None:
        eligible = np.ones(len(x), bool)
    if label_weights is None:
        label_weights = np.ones(len(x))
    for i, origin in enumerate(x.index):
        while head < len(x) and targets[head] <= origin:
            if eligible[head] and np.isfinite(labels[head]):
                state = states.setdefault(groups[head], OnlineRidge(x.shape[1], alpha))
                state.update(xa[head], labels[head], label_weights[head])
            head += 1
        state = states.get(groups[i])
        result[i] = state.predict(xa[i]) if state else 0.
    return result, states


def _regressor(config, classifier=False):
    cls = LGBMClassifier if classifier else LGBMRegressor
    return make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True),
        cls(n_estimators=config.trees, learning_rate=.04, num_leaves=15,
            min_child_samples=40, reg_lambda=10, verbosity=-1, n_jobs=2, random_state=config.seed))


def _ridge():
    return make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True), StandardScaler(), Ridge(alpha=30))


def _seven_voting(config):
    common = dict(n_estimators=config.trees, random_state=config.seed)
    models = [
        ('rf', RandomForestRegressor(**common, min_samples_leaf=10, n_jobs=2)),
        ('et', ExtraTreesRegressor(**common, min_samples_leaf=10, n_jobs=2)),
        ('gb', GradientBoostingRegressor(**common, max_depth=3, min_samples_leaf=20)),
        ('hgb', HistGradientBoostingRegressor(max_iter=config.trees, max_leaf_nodes=15,
            early_stopping=False, random_state=config.seed)),
        ('xgb', XGBRegressor(**common, max_depth=4, learning_rate=.05, n_jobs=2)),
        ('lgb', LGBMRegressor(**common, num_leaves=15, verbosity=-1, n_jobs=2)),
        ('mlp', MLPRegressor(hidden_layer_sizes=(32, 16), max_iter=120,
            early_stopping=False, random_state=config.seed))]
    return VotingRegressor([(name, make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True),
        StandardScaler(), model)) for name, model in models], n_jobs=1)


class Multistage1152:
    def __init__(self, data, config=None):
        self.data = data.sort_index().copy()
        self.config = config or MultiConfig()
        self.flow = {}
        self.flow_error = {}
        self.quantity = {}
        self.frames = {}
        self.models = {}
        self.predictions = {}
        self.linear_frames = {}
        self.weekend_frames = {}
        self.flow_cache = {}
        self.fit_audit = []
        self.forecasts = None

    @staticmethod
    def base_columns(rest):
        return REST_BASE if rest else WEEKDAY_BASE

    @staticmethod
    def stage_columns(rest):
        inp = (REST_BASE if rest else WEEKDAY_BASE) + ADDED13
        inp1 = inp + ([] if rest else ['빠질확률', '빠질대수']) + ADDED14
        return inp, inp1, inp1 + ['수량_같은시', '수량_같은종류']

    def is_rest(self, times):
        times = pd.DatetimeIndex(times)
        kr = holidays.country_holidays('KR', years=sorted(set(times.year)), observed=True)
        extra = pd.to_datetime(self.data.attrs.get('extra_closed_days', ()))
        return ((times.day_of_week >= 5) | times.normalize().isin(pd.to_datetime(list(kr))) |
            times.normalize().isin(extra))

    def _weather_at(self, origins, targets):
        w = self.data.reindex(targets)[WEATHER].copy()
        w.index = origins
        future = np.asarray(targets > origins)
        w.loc[future, :] = np.nan
        if self.forecasts is not None and future.any():
            # Join by valid time, then choose the latest vintage available at each origin.
            # This also avoids scanning a forecast table once per historical training row.
            left = pd.DataFrame({'_origin': origins[future], '예보시각': targets[future],
                '_pos': np.flatnonzero(future)})
            matched = left.merge(self.forecasts, on='예보시각', how='inner')
            matched = matched.loc[matched['발표시각'] <= matched['_origin']]
            matched = matched.sort_values('발표시각').drop_duplicates('_pos', keep='last')
            if len(matched):
                w.iloc[matched['_pos'].to_numpy(dtype=int)] = matched[WEATHER].to_numpy(float)
        return w

    def basic(self, origins, targets):
        origins, targets = pd.DatetimeIndex(origins), pd.DatetimeIndex(targets)
        x = pd.DataFrame(index=origins)
        x['시간_sin'] = np.sin(2*np.pi*targets.hour/24)
        x['시간_cos'] = np.cos(2*np.pi*targets.hour/24)
        for q in range(1, 5):
            x[f'{q}분기'] = (targets.quarter == q).astype(int)
        for j, name in enumerate('월화수목금토일'):
            x[f'요일_{name}'] = (targets.day_of_week == j).astype(int)
        kr = holidays.country_holidays('KR', years=sorted(set(targets.year)), observed=True)
        extra = pd.to_datetime(self.data.attrs.get('extra_closed_days', ()))
        x['공휴일'] = (targets.normalize().isin(pd.to_datetime(list(kr))) |
            targets.normalize().isin(extra)).astype(int)
        x[WEATHER] = self._weather_at(origins, targets)
        for name, start, end in [('출근전_강수', 3, 6), ('출근길_강수', 7, 9),
                ('퇴근전_강수', 13, 16), ('퇴근길_강수', 17, 19),
                ('오전_강수', 9, 12), ('오후_강수', 13, 18)]:
            values = []
            for hour in range(start, end+1):
                times = targets.normalize() + pd.Timedelta(hours=hour)
                if self.forecasts is None:
                    v = self.data['시간강수량(mm)'].reindex(times).to_numpy(dtype=float, copy=True)
                    v[np.asarray(times > origins)] = np.nan
                else:
                    v = self._weather_at(origins, times)['시간강수량(mm)'].to_numpy(float)
                values.append(v)
            # Any unknown hour keeps the daily-window total unknown.
            x[name] = np.sum(np.column_stack(values), axis=1)
        return x

    def _fit(self, model, x, y, stage, cutoff, weights=None):
        good = pd.Series(np.isfinite(np.asarray(y, float)), index=x.index)
        x, y = x.loc[good], np.asarray(y, float)[good.to_numpy()]
        if len(x) < self.config.min_rows:
            return None
        if len(x) > self.config.max_fit_rows:
            take = np.linspace(0, len(x)-1, self.config.max_fit_rows).astype(int)
            x, y = x.iloc[take], y[take]
            if weights is not None:
                weights = np.asarray(weights)[good.to_numpy()][take]
        elif weights is not None:
            weights = np.asarray(weights)[good.to_numpy()]
        kwargs = {}
        if weights is not None:
            kwargs[f'{model.steps[-1][0]}__sample_weight'] = weights
        with warnings.catch_warnings(), threadpool_limits(limits=2):
            warnings.simplefilter('ignore', ConvergenceWarning)
            model.fit(x, y, **kwargs)
        self.fit_audit.append({'단계': stage, '학습기준': pd.Timestamp(cutoff), '학습행수': len(x),
            '마지막입력시각': x.index.max()})
        return model

    @staticmethod
    def _predict(model, x, probability=False):
        if model is None:
            return np.full(len(x), np.nan)
        with threadpool_limits(limits=2):
            if probability:
                classes = model.steps[-1][1].classes_
                if 1 not in classes:
                    return np.zeros(len(x))
                return model.predict_proba(x)[:, list(classes).index(1)]
            return model.predict(x)

    def fit_base(self):
        """Flow OOF from 2023, quantity OOF from 2024; final base cutoff 2026-01-01."""
        d = self.data
        known = d.index[d.index < pd.Timestamp('2026-01-01')]
        basic = self.basic(known, known)
        flow_oof = pd.DataFrame(index=d.index, columns=['예측_대여', '예측_반납'], dtype=float)
        for year in range(2023, 2027):
            cutoff = pd.Timestamp(year=year, month=1, day=1)
            for rest in (False, True):
                cols = self.base_columns(rest)
                train = known[(known < cutoff) & (self.is_rest(known) == rest)]
                hold = known[(known.year == year) & (self.is_rest(known) == rest)]
                for label, output in [('대여수', '예측_대여'), ('반납수', '예측_반납')]:
                    m = self._fit(_regressor(self.config), basic.loc[train, cols], d.loc[train, label],
                        f'①{label}-{rest}', cutoff)
                    if m is None:
                        raise ValueError(f'{year} {label} 학습자료 부족')
                    self.flow[(year, rest, label)] = m
                    residual = d[label] - flow_oof[output]
                    err_train = train[residual.reindex(train).notna()]
                    em = self._fit(_regressor(self.config), basic.loc[err_train, cols],
                        residual.reindex(err_train), f'①{label}오차-{rest}', cutoff)
                    self.flow_error[(year, rest, label)] = em
                    if len(hold):
                        pred = self._predict(m, basic.loc[hold, cols])
                        if em is not None:
                            pred += self._predict(em, basic.loc[hold, cols])
                        flow_oof.loc[hold, output] = np.maximum(0, pred)
            if year >= 2024:
                qty_x = basic.join(flow_oof[['예측_대여', '예측_반납']])
                for rest in (False, True):
                    tr = known[(known.year >= 2023) & (known < cutoff) & (self.is_rest(known) == rest)]
                    tr = tr[d['수량'].reindex(tr).notna() & flow_oof['예측_대여'].reindex(tr).notna()]
                    cols = self.base_columns(rest) + ['예측_대여', '예측_반납']
                    m = self._fit(_seven_voting(self.config), qty_x.loc[tr, cols], d.loc[tr, '수량'],
                        f'②7개Voting-{rest}', cutoff)
                    if m is None:
                        raise ValueError('수량 Voting 학습자료 부족')
                    self.quantity[(year, rest)] = m
            print(f'①② 연도별 시간순 학습 완료: {year}', flush=True)
        self.flow_oof = flow_oof
        return self

    def forecast_base(self, origins, k):
        origins = pd.DatetimeIndex(origins)
        targets = origins + pd.Timedelta(hours=k)
        x = self.basic(origins, targets)
        rents, returns, qty = np.full(len(x), np.nan), np.full(len(x), np.nan), np.full(len(x), np.nan)
        for year in sorted(set(origins.year)):
            model_year = min(year, 2026)
            if model_year < 2024:
                continue
            for rest in (False, True):
                mask = (origins.year == year) & (self.is_rest(targets) == rest)
                pos = np.flatnonzero(mask)
                if not len(pos):
                    continue
                cols = self.base_columns(rest)
                for label, dest in [('대여수', rents), ('반납수', returns)]:
                    pred = self._predict(self.flow[(model_year, rest, label)], x.iloc[pos][cols])
                    em = self.flow_error[(model_year, rest, label)]
                    if em is not None:
                        pred += self._predict(em, x.iloc[pos][cols])
                    dest[pos] = np.maximum(0, pred)
                qx = x.iloc[pos].copy()
                qx['예측_대여'], qx['예측_반납'] = rents[pos], returns[pos]
                qty[pos] = np.maximum(0, self._predict(self.quantity[(model_year, rest)],
                    qx[cols + ['예측_대여', '예측_반납']]))
        x['예측_대여'], x['예측_반납'], x['ŷ'] = rents, returns, qty
        return x

    def build_frame(self, k, end=None):
        d = self.data
        end = d.index.max() if end is None else pd.Timestamp(end)
        origins = d.index[(d.index >= '2024-01-01') & (d.index <= end) & d['수량'].notna()]
        target = origins + pd.Timedelta(hours=k)
        x = self.forecast_base(origins, k)
        y = d['수량']
        error = pd.Series(y.reindex(target).to_numpy() - x['ŷ'].to_numpy(), index=target).reindex(d.index)
        def at(series, times=origins):
            return series.reindex(times).to_numpy()
        x['지금_수량'] = at(y)
        x['변화1'], x['변화3'] = at(y-y.shift(1)), at(y-y.shift(3))
        x['지금_오차'] = at(error)
        x['최근24_오차'] = at(error.rolling(24, min_periods=1).mean())
        x['최근7일_오차'] = at(error.rolling(168, min_periods=1).mean())
        previous_target = target - pd.Timedelta(days=int(np.ceil(k/24)))
        x['어제_오차'], x['어제_수량'] = at(error, previous_target), at(y, previous_target)
        if k not in self.flow_cache:
            self.flow_cache[k] = x[['예측_대여', '예측_반납']].copy()
        total_rent = np.zeros(len(x)); total_return = np.zeros(len(x))
        for step in range(1, k+1):
            if step not in self.flow_cache:
                self.flow_cache[step] = self.forecast_base(origins, step)[['예측_대여', '예측_반납']]
            z = self.flow_cache[step].reindex(origins)
            total_rent += z['예측_대여'].to_numpy()
            total_return += z['예측_반납'].to_numpy()
        x['합_대여'], x['합_반납'] = total_rent, total_return
        delta = y.diff()
        drop = (delta <= -25).astype(float).where(delta.notna())
        x['최근7일_빠짐'] = at(drop.rolling(168, min_periods=1).sum())
        last = pd.Series(d.index.where(drop.eq(1)), index=d.index).ffill()
        x['빠진뒤_시간'] = at(pd.Series((d.index-last)/pd.Timedelta(hours=1), index=d.index))
        x['같은시간_빠짐'] = at(pd.concat([drop.shift(24*j) for j in range(1, 8)], axis=1).mean(axis=1))
        x['지금_6'], x['지금_12'] = at(y.shift(6)), at(y.shift(12))
        x['수량_7일전'], x['오차_7일전'] = at(y, target-pd.Timedelta(days=7)), at(error, target-pd.Timedelta(days=7))
        old_target = previous_target
        old_origin = origins-pd.Timedelta(days=int(np.ceil(k/24)))
        x['변화_어제'] = at(y, old_target)-at(y, old_origin)
        x['최대24'], x['최소24'] = at(y.rolling(24, min_periods=1).max()), at(y.rolling(24, min_periods=1).min())
        x['평균7일'] = at(y.rolling(168, min_periods=1).mean())
        x['지금_쉬는날'] = self.is_rest(origins).astype(int)
        x['전날_쉬는날'] = self.is_rest(origins-pd.Timedelta(days=1)).astype(int)
        x['다음날_쉬는날'] = self.is_rest(origins+pd.Timedelta(days=1)).astype(int)
        if self.forecasts is None:
            x['비_사이'] = np.nan
        else:
            x['비_사이'] = np.sum(np.column_stack([self._weather_at(origins,
                origins+pd.Timedelta(hours=j))['시간강수량(mm)'].to_numpy() for j in range(1, k+1)]), axis=1)
        x['시'], x['k'] = target.hour, k
        same_hour = pd.concat([pd.Series(at(y, target-pd.Timedelta(days=j)), index=origins)
            for j in range(1, 8)], axis=1)
        # Some target-day offsets are still future for k > 24: mask before averaging.
        for j in range(1, 8):
            unavailable = target-pd.Timedelta(days=j) > origins
            same_hour.loc[unavailable, j-1] = np.nan
        x['수량_같은시'] = same_hour.mean(axis=1)
        same_kind = same_hour.copy()
        for j in range(1, 8):
            mask = self.is_rest(target-pd.Timedelta(days=j)) != self.is_rest(target)
            same_kind.loc[mask, j-1] = np.nan
        x['수량_같은종류'] = same_kind.mean(axis=1)
        x['목표시각'], x['쉬는날'], x['y'] = target, self.is_rest(target), at(y, target)
        # Drop labels require complete hourly inventory coverage, never label missing as no-drop.
        future_drop = np.column_stack([at(drop, origins+pd.Timedelta(hours=j)) for j in range(1, min(k, 12)+1)])
        complete = np.isfinite(future_drop).all(axis=1)
        x['빠짐정답'] = np.where(complete, np.max(np.where(np.isfinite(future_drop), future_drop, -np.inf), axis=1), np.nan)
        self.frames[k] = x
        return x

    def _forward_static(self, k, x, columns_by_kind, label, stage,
            classifier=False, recent=False, hourly=False, drop_label=False):
        result = np.full(len(x), np.nan)
        cuts = ([pd.Timestamp('2024-07-01'), pd.Timestamp('2025-01-01'), pd.Timestamp('2026-01-01')]
            if classifier else [pd.Timestamp('2025-01-01'), pd.Timestamp('2026-01-01')])
        maturity = x.index + pd.Timedelta(hours=min(k, 12)) if drop_label else pd.DatetimeIndex(x['목표시각'])
        values = np.asarray(label, float)
        for ci, cutoff in enumerate(cuts):
            upper = cuts[ci+1] if ci+1 < len(cuts) else pd.Timestamp('2100-01-01')
            for rest in (False, True):
                if classifier and rest:
                    continue
                cols = columns_by_kind[rest]
                train = (maturity < cutoff) & (x['쉬는날'].to_numpy() == rest) & np.isfinite(values)
                pred = (x.index >= cutoff) & (x.index < upper) & (x['쉬는날'].to_numpy() == rest)
                if not train.any() or not pred.any():
                    continue
                model = _regressor(self.config, classifier) if not hourly else _ridge()
                weights = None
                if recent:
                    weights = np.exp2(-np.maximum(0, np.asarray((cutoff-maturity[train])/pd.Timedelta(days=1)))/270)
                key = (stage, k, rest, cutoff)
                m = self.models.get(key)
                if key not in self.models:
                    m = self._fit(model, x.loc[train, cols], values[train], stage, cutoff, weights)
                    self.models[key] = m
                result[pred] = self._predict(m, x.loc[pred, cols], classifier)
                if hourly:
                    # Hour-specific Ridge; global day-kind model is a sparse-data fallback.
                    for hour in range(24):
                        ht = train & x['시'].eq(hour).to_numpy()
                        hp = pred & x['시'].eq(hour).to_numpy()
                        if ht.sum() < self.config.min_rows or not hp.any():
                            continue
                        hw = None
                        if recent:
                            hw = np.exp2(-np.maximum(0, np.asarray((cutoff-maturity[ht])/pd.Timedelta(days=1)))/270)
                        hkey = (stage, k, rest, cutoff, hour)
                        hm = self.models.get(hkey)
                        if hkey not in self.models:
                            hm = self._fit(_ridge(), x.loc[ht, cols], values[ht], stage+f'-{hour}시', cutoff, hw)
                            self.models[hkey] = hm
                        result[hp] = self._predict(hm, x.loc[hp, cols])
        return result

    def _error_db(self, x, p):
        e = x['지금_오차'].to_numpy(float)
        rain = np.log1p(np.maximum(0, x['비_사이'].to_numpy(float)))
        a = np.column_stack([p/30, x['지금_수량']/30, x['변화3']/15, e/12,
            x['최근24_오차']/12, x['기온']/10, rain, np.sin(2*np.pi*x.index.day_of_week/7)/2])
        labels = x['y'].to_numpy(float)-p
        target = pd.DatetimeIndex(x['목표시각'])
        adjustment = np.zeros(len(x))
        archive = []
        head = 0
        for i, origin in enumerate(x.index):
            while head < len(x) and target[head] <= origin:
                if np.isfinite(labels[head]) and np.isfinite(a[head]).any():
                    archive.append(head)
                head += 1
            # Keep recent cases; unavailable weather dimensions do not become observed zeros.
            candidates = np.asarray(archive[-512:], dtype=int)
            if len(candidates) < self.config.db_min_rows or not np.isfinite(p[i]):
                continue
            valid = np.isfinite(a[candidates]) & np.isfinite(a[i])
            count = valid.sum(axis=1)
            distance = np.sum(np.where(valid, (a[candidates]-a[i])**2, 0), axis=1)/np.maximum(1, count)
            distance[count < 4] = np.inf
            best = np.argsort(distance)[:self.config.db_neighbors]
            best = best[np.isfinite(distance[best])]
            if len(best):
                weight = 1/(distance[best]+.1)
                adjustment[i] = np.average(labels[candidates[best]], weights=weight)
        return adjustment

    def fit_middle(self, k):
        x = self.frames[k]
        inputs = {r: self.stage_columns(r)[0] for r in (False, True)}
        layer1 = {r: self.stage_columns(r)[1] for r in (False, True)}
        layer2 = {r: self.stage_columns(r)[2] for r in (False, True)}
        p3 = np.full(len(x), np.nan)
        for rest in (False, True):
            mask = x['쉬는날'].eq(rest)
            part = x.loc[mask]
            correction, state = delayed_ridge(part[inputs[rest]], part['y']-part['ŷ'],
                part['목표시각'], part['시'].to_numpy(), self.config.online_alpha)
            p3[mask] = part['ŷ'].to_numpy()+correction
            self.models[('③online', k, rest)] = state
        x['빠질확률'] = self._forward_static(k, x, {r: inputs[r]+DROP3 for r in (False, True)},
            x['빠짐정답'], '④빠짐', classifier=True, drop_label=True)
        x.loc[x['쉬는날'], '빠질확률'] = np.nan
        x['빠질대수'] = x['빠질확률']*x['지금_수량']
        l1 = self._forward_static(k, x, layer1, x['y']-x['지금_수량'], '⑤LGBM1')+x['지금_수량'].to_numpy()
        l2 = self._forward_static(k, x, layer1, x['y']-x['ŷ'], '⑤LGBM2')+x['ŷ'].to_numpy()
        ridge_label = x['y']-x['지금_수량'] if k <= 6 else x['y']
        ridge = self._forward_static(k, x, layer1, ridge_label, '⑤Ridge', hourly=True)
        if k <= 6:
            ridge += x['지금_수량'].to_numpy()
        weekday = ~x['쉬는날'].to_numpy()
        p13 = .25*p3+.25*l1+.5*ridge
        if k <= 3:
            p13[weekday] = .2*p3[weekday]+.2*l1[weekday]+.6*ridge[weekday]
        else:
            p13[weekday] = (p3[weekday]+l1[weekday]+l2[weekday]+ridge[weekday])/4
        # ⑤-1: hourly w,b trained on matured forecast errors, one fit per target hour.
        online_x = pd.DataFrame({'지금오차/20': x['지금_오차']/20}, index=x.index)
        pc, state = delayed_ridge(online_x, x['y']-p13, x['목표시각'],
            x['시'].to_numpy(), self.config.online_alpha, eligible=x.index.year >= 2025)
        self.models[('⑤1online', k)] = state
        p13_free = p13+pc
        p13_db = p13_free+self._error_db(x, p13_free)
        if k >= 24 or x['쉬는날'].any():
            recent = k >= 24
            a = self._forward_static(k, x, layer2, x['y']-x['지금_수량'], '⑥LGBM1', recent=recent)+x['지금_수량'].to_numpy()
            b = self._forward_static(k, x, layer2, x['y']-x['ŷ'], '⑥LGBM2', recent=recent)+x['ŷ'].to_numpy()
            if recent:
                c = self._forward_static(k, x, layer2, ridge_label, '⑥Ridge', recent=True)
                if k <= 6:
                    c += x['지금_수량'].to_numpy()
                dedicated = (a+b+c)/3
            else:
                dedicated = (a+b)/2
            use = x['쉬는날'].to_numpy() | (k >= 24)
            p14 = p13_free.copy()
            p14[use] = .5*p13_free[use]+.5*dedicated[use]
        else:
            p14 = p13_free
        x['오차AI'], x['13번_DB없음'], x['13번_DB포함'], x['14번_DB없음'] = p3, p13_free, p13_db, p14
        return x

    def _mature_error_series(self, k, column='14번_DB없음'):
        x = self.frames[k]
        return pd.Series(x['y'].to_numpy()-x[column].to_numpy(), index=pd.DatetimeIndex(x['목표시각'])).reindex(self.data.index)

    def finish(self, k):
        x, d = self.frames[k], self.data
        origins = x.index
        def at(series):
            return series.reindex(origins).to_numpy()
        base_error = pd.Series(x['y'].to_numpy()-x['ŷ'].to_numpy(),
            index=pd.DatetimeIndex(x['목표시각'])).reindex(d.index)
        ek = self._mature_error_series(k)
        z = pd.DataFrame(index=origins)
        z['p'] = x['14번_DB없음']
        z['하루오차'] = at(base_error.rolling(24, min_periods=1).mean())
        z['7일오차'] = at(base_error.rolling(168, min_periods=1).mean())
        same_kind_error = base_error.where(d['쉬는날']).rolling(72, min_periods=1).mean()
        work_error = base_error.where(~d['쉬는날']).rolling(72, min_periods=1).mean()
        z['같은종류오차'] = np.where(x['쉬는날'], at(same_kind_error), at(work_error))
        avg24 = d['수량'].rolling(24, min_periods=1).mean()
        z['하루수량'], z['7일수량'] = at(avg24), at(d['수량'].rolling(168, min_periods=1).mean())
        z['하루변화'] = at(avg24-avg24.shift(24))
        z['하루Ek'], z['7일Ek'] = at(ek.rolling(24, min_periods=1).mean()), at(ek.rolling(168, min_periods=1).mean())
        z['ŷ차이'] = x['14번_DB없음']-x['ŷ']
        extra = []
        for j in ERROR_HORIZONS:
            if j not in self.frames:
                # Explicit missing archive, never substitute a current/future error.
                z[f'E{j}'], z[f'E{j}_하루'] = np.nan, np.nan
            else:
                error = self._mature_error_series(j)
                z[f'E{j}'], z[f'E{j}_하루'] = at(error), at(error.rolling(24, min_periods=1).mean())
            extra += [f'E{j}', f'E{j}_하루']
            if j > k:
                # Both predictions refer to the same target, issued at different origins.
                if j in self.frames:
                    other = self.frames[j]
                    other_p = pd.Series(other['14번_DB없음'].to_numpy(), index=pd.DatetimeIndex(other['목표시각']))
                    z[f'바뀜{j}'] = x['14번_DB없음'].to_numpy()-other_p.reindex(pd.DatetimeIndex(x['목표시각'])).to_numpy()
                else:
                    z[f'바뀜{j}'] = np.nan
                extra.append(f'바뀜{j}')
        z['지금과차이'] = x['14번_DB없음']-x['지금_수량']
        extra.append('지금과차이')
        self.linear_frames[k] = z.copy()
        correction = np.zeros(len(x))
        segment = np.select([x['시'].le(6), x['시'].le(16)], [0, 1], default=2)
        weights = np.where(pd.DatetimeIndex(x['목표시각']).year >= 2026, 10., 3.)
        for rest in (False, True):
            mask = x['쉬는날'].eq(rest).to_numpy()
            if not rest and k <= 3:
                continue
            cols = STAGE7_COMMON+([] if rest else extra)
            part = z.loc[mask, cols]
            corr, state = delayed_ridge(part, (x['y']-x['14번_DB없음']).loc[mask],
                x.loc[mask, '목표시각'], segment[mask], self.config.online_alpha,
                label_weights=weights[mask], eligible=x.index[mask].year >= 2025)
            correction[mask] = corr
            self.models[('⑦online', k, rest)] = state
        p15 = x['14번_DB없음'].to_numpy()+correction
        # For weekday 1..3, use 13 incl. DB; stage 7 uses the DB-free path elsewhere.
        bypass = (~x['쉬는날']).to_numpy() & (k <= 3)
        p15[bypass] = x['13번_DB포함'].to_numpy()[bypass]
        p8 = p15.copy()
        if k in (9, 12, 24):
            # Weekend stage 8 learns prequentially on 2026 matured errors only.
            error = pd.Series(x['y'].to_numpy()-p15, index=pd.DatetimeIndex(x['목표시각'])).reindex(d.index)
            weekend_error = error.where(d['쉬는날'])
            same_hour = pd.concat([weekend_error.shift(24*j) for j in range(1, 8)], axis=1)
            last_error = error.ffill()
            latest3 = error.dropna().rolling(3, min_periods=1).mean().reindex(d.index).ffill()
            u = pd.DataFrame(index=origins)
            u['그시간오차'] = at(same_hour.mean(axis=1))
            u['그시간오차×같은종류'] = u['그시간오차']*x['쉬는날'].astype(int)
            u['최근24평균오차'] = at(error.rolling(24, min_periods=1).mean())
            u['최근24평균오차×같은종류'] = u['최근24평균오차']*x['쉬는날'].astype(int)
            u['마지막3개평균오차'], u['마지막오차'], u['p'] = at(latest3), at(last_error), p15
            self.weekend_frames[k] = u.copy()
            # OnlineRidge supplies the eighth value, the intercept; three separate segments.
            mask = x['쉬는날'].to_numpy() & (origins.year >= 2026)
            if mask.any():
                corr, state = delayed_ridge(u.loc[mask], (x['y']-p15).loc[mask],
                    x.loc[mask, '목표시각'], segment[mask], self.config.online_alpha,
                    eligible=pd.DatetimeIndex(x.loc[mask, '목표시각']).year >= 2026)
                p8[mask] += corr
                self.models[('⑧online', k)] = state
        result = pd.DataFrame({'목표시각': x['목표시각'], '몇시간뒤': k,
            '종류': np.where(x['쉬는날'], '쉬는날', '평일'), '기본_수량': x['ŷ'],
            '오차AI': x['오차AI'], '13번_DB없음': x['13번_DB없음'], '14번_DB없음': x['14번_DB없음'],
            '15번': p15, '최종_반올림전': np.maximum(0, p8), '실제대수': x['y']}, index=origins)
        # Unknown/inadequately-trained predictions stay missing rather than silently becoming zero.
        result['예측대수'] = pd.array(np.floor(result['최종_반올림전']+.5), dtype='Int64')
        result['절대오차'] = (result['실제대수']-result['예측대수'].astype(float)).abs()
        result['오차율(%)'] = result['절대오차']/result['실제대수'].replace(0, np.nan)*100
        result['10%이내'] = pd.array(np.where(result['실제대수'].gt(0) & result['예측대수'].notna(),
            result['절대오차'].le(result['실제대수']*.1), pd.NA), dtype='boolean')
        self.predictions[k] = result
        return result

    def fit(self, end=None):
        if not self.quantity:
            self.fit_base()
        self.flow_cache.clear()
        for k in self.config.horizons:
            if not 1 <= k <= 48:
                raise ValueError('예측 간격은 1~48시간이어야 합니다.')
            self.build_frame(k, end=end)
            self.fit_middle(k)
            print(f'③~⑥ 완료: {k}시간, {len(self.frames[k]):,}개 기준시각', flush=True)
        for k in self.config.horizons:
            self.finish(k)
        return self

    def forecast(self, at, weather_forecast=None):
        """Reconstruct a forecast at t; rows with targets after t never update the online models."""
        at = pd.Timestamp(at)
        if at.tzinfo is not None:
            at = at.tz_convert('Asia/Seoul').tz_localize(None)
        if at not in self.data.index or pd.isna(self.data.at[at, '수량']):
            raise ValueError('기준시각의 실제 수량이 필요합니다. update_actual로 추가하세요.')
        if weather_forecast is not None:
            f = weather_forecast.copy()
            need = {'발표시각', '예보시각', *WEATHER}
            if not need.issubset(f):
                raise ValueError(f'예보 필수 컬럼: {sorted(need)}')
            for c in ('발표시각', '예보시각'):
                f[c] = _local_time(f[c])
            # Use only forecast vintages issued by this origin.
            valid = f.loc[f['발표시각'] <= at].copy()
            self.forecasts = (pd.concat([self.forecasts, valid], ignore_index=True)
                if self.forecasts is not None else valid)
            self.forecasts = self.forecasts.drop_duplicates(['발표시각', '예보시각'], keep='last')
        # Previously supplied forecast vintages stay in memory when no new table is passed.
        # Recompute only if origin or forecast vintage changed; quantity/flow models remain fitted.
        self.flow_cache.clear()
        for k in self.config.horizons:
            self.build_frame(k, end=at)
            self.fit_middle(k)
        rows = []
        for k in self.config.horizons:
            r = self.finish(k).loc[[at]].copy()
            r.insert(0, '기준시각', at)
            rows.append(r)
        result = pd.concat(rows, ignore_index=True).sort_values('몇시간뒤')
        # A forecast response does not reveal observations after its declared origin.
        for col in ('실제대수', '절대오차', '오차율(%)'):
            result[col] = np.nan
        result['10%이내'] = pd.array([pd.NA]*len(result), dtype='boolean')
        return result

    def update_actual(self, time, quantity, observed_weather=None):
        time = pd.Timestamp(time)
        if time.tzinfo is not None:
            time = time.tz_convert('Asia/Seoul').tz_localize(None)
        if time != time.floor('h') or not np.isfinite(quantity) or quantity < 0:
            raise ValueError('시간 단위 시각과 0 이상의 실제 수량이 필요합니다.')
        full = pd.date_range(min(self.data.index.min(), time), max(self.data.index.max(), time), freq='h')
        self.data = self.data.reindex(full)
        self.data.at[time, '수량'] = float(quantity)
        self.data['쉬는날'] = self.is_rest(self.data.index)
        if observed_weather is not None:
            for col, value in observed_weather.items():
                if col not in WEATHER:
                    raise ValueError(f'알 수 없는 날씨 컬럼: {col}')
                self.data.at[time, col] = value
        self.flow_cache.clear()

    def evaluate(self, start='2026-01-01', end=None):
        rows = []
        for k, result in self.predictions.items():
            s = result.loc[result.index >= pd.Timestamp(start)]
            if end is not None:
                s = s.loc[pd.to_datetime(s['목표시각']) <= pd.Timestamp(end)]
            s = s.dropna(subset=['실제대수', '예측대수'])
            if not len(s):
                continue
            rows.append({'몇시간뒤': k, '비교행수': len(s), 'MAE': s['절대오차'].mean(),
                'RMSE': np.sqrt(mean_squared_error(s['실제대수'], s['예측대수'].astype(float))),
                'MAPE(%)': s['오차율(%)'].mean(), '10%이내(%)': s['10%이내'].mean()*100})
        return pd.DataFrame(rows).set_index('몇시간뒤') if rows else pd.DataFrame()


def feature_manifest():
    rows = []
    for rest in (False, True):
        base = REST_BASE if rest else WEEKDAY_BASE
        inp, inp1, inp2 = Multistage1152.stage_columns(rest)
        for stage, cols, target in [
            ('①대여', base, '대여수'), ('①반납', base, '반납수'),
            ('②7개Voting', base+['예측_대여', '예측_반납'], 'y'),
            ('③오차AI', inp, 'y−ŷ'),
            ('⑤LGBM1', inp1, 'y−지금_수량'), ('⑤LGBM2', inp1, 'y−ŷ'),
            ('⑤Ridge', inp1, 'k≤6: y−지금_수량 / 그 외 y'),
            ('⑥전용/최근중시', inp2, 'y−지금_수량 / y−ŷ / Ridge')]:
            rows.append({'종류': '쉬는날' if rest else '평일', '단계': stage,
                '특성수': len(cols), 'target': target, 'feature': ', '.join(cols)})
        if not rest:
            rows.append({'종류': '평일', '단계': '④빠짐', '특성수': len(inp+DROP3),
                'target': '최대 12시간 내 25대 이상 감소', 'feature': ', '.join(inp+DROP3)})
    return pd.DataFrame(rows)


def run_multistage_tests(pipeline, cutoff='2026-12-08 20:00'):
    """Data-contract, actual model execution, and future-information isolation tests."""
    checks = []
    cutoff = pd.Timestamp(cutoff)
    assert (len(WEEKDAY_BASE), len(REST_BASE)) == (21, 17)
    for rest, expected in [(False, (34, 50, 52)), (True, (30, 44, 46))]:
        lists = pipeline.stage_columns(rest)
        assert tuple(map(len, lists)) == expected
        assert all(len(cols) == len(set(cols)) for cols in lists)
    checks.append('평일·쉬는 날 단계별 feature 개수 및 중복 없음')
    holiday = pd.Timestamp('2023-01-01 12:00')
    assert pipeline.basic([holiday], [holiday])['공휴일'].iloc[0] == 1
    checks.append('일요일과 겹친 공휴일도 공휴일 feature가 1')
    assert pipeline.data.loc['2026-07-01':, ['대여수', '반납수']].isna().all().all()
    checks.append('대여·반납 원시자료 범위 밖의 정답은 결측 유지')
    for model in pipeline.quantity.values():
        assert len(model.estimators_) == 7
    checks.append('수량 Voting 7개 모델 실제 학습 완료')
    times = pd.date_range(cutoff-pd.Timedelta(hours=2), cutoff, freq='h')
    basic = pipeline.basic(times, times+pd.Timedelta(hours=1))
    assert basic[WEATHER].isna().all().all()
    checks.append('미래 날씨 관측값이 예보 없이 입력되지 않음')
    saved_forecasts = pipeline.forecasts
    f = pd.DataFrame({'발표시각': [cutoff+pd.Timedelta(hours=1)],
        '예보시각': [cutoff+pd.Timedelta(hours=2)], **{c: [999.] for c in WEATHER}})
    pipeline.forecasts = f
    assert pipeline.basic([cutoff], [cutoff+pd.Timedelta(hours=2)])[WEATHER].isna().all().all()
    f.loc[0, '발표시각'] = cutoff-pd.Timedelta(hours=1)
    pipeline.forecasts = f
    np.testing.assert_allclose(pipeline.basic([cutoff], [cutoff+pd.Timedelta(hours=2)])[WEATHER], 999.)
    pipeline.forecasts = saved_forecasts
    checks.append('예보 발표시각 검증: 미래 발표는 제외, 과거 발표는 사용')
    rng = np.random.default_rng(42)
    a = rng.normal(size=(40, 3)); b = rng.normal(size=40); weights = rng.uniform(.5, 3, 40)
    r = OnlineRidge(3, alpha=15)
    for row, label, weight in zip(a, b, weights):
        r.update(row, label, weight)
    design = np.vstack([r.vector(row) for row in a])
    expected = np.linalg.solve(design.T @ (weights[:, None]*design)+15*np.eye(4), design.T @ (weights*b))
    np.testing.assert_allclose(r.coef, expected, rtol=1e-8, atol=1e-8)
    checks.append('매시간 온라인 갱신과 가중 Ridge 전체 재학습의 수학적 동등성')
    idx = pd.date_range('2025-01-01', periods=40, freq='h')
    features = pd.DataFrame(a, index=idx)
    labels = b.copy()
    first, _ = delayed_ridge(features, labels, idx+pd.Timedelta(hours=2), np.zeros(40))
    labels[-1] = 1e9
    second, _ = delayed_ridge(features, labels, idx+pd.Timedelta(hours=2), np.zeros(40))
    np.testing.assert_allclose(first, second)
    checks.append('아직 목표시각이 지나지 않은 정답으로 온라인 보정이 갱신되지 않음')
    audit = pd.DataFrame(pipeline.fit_audit)
    assert (audit['마지막입력시각'] < audit['학습기준']).all()
    checks.append('정적 모델의 시간순 학습 경계 확인')
    snapshots = []
    for k, table in pipeline.predictions.items():
        assert cutoff in table.index
        last = table.loc[[cutoff]]
        assert last['예측대수'].notna().all() and last['예측대수'].ge(0).all()
        snapshots.append(last)
    assert len(snapshots) == len(pipeline.config.horizons)
    checks.append('요청한 모든 간격에서 실제 수량 기반 비음수 예측 실행')
    # A full pipeline perturbation, not just a check of feature formulas.
    k = min(pipeline.frames)
    saved_data = pipeline.data.copy(deep=True)
    saved_frame = pipeline.frames[k].copy(deep=True)
    saved_prediction = pipeline.predictions[k].copy(deep=True)
    try:
        later = pipeline.data.index > cutoff
        pipeline.data.loc[later, ['수량']+WEATHER+['대여수', '반납수']] = 1e6
        pipeline.flow_cache.clear()
        changed = pipeline.build_frame(k, end=cutoff)
        # Target labels are allowed to change; model features and issued forecasts must not.
        for rest in (False, True):
            cols = pipeline.stage_columns(rest)[0]
            np.testing.assert_allclose(saved_frame.loc[:cutoff, cols], changed.loc[:cutoff, cols], equal_nan=True)
        pipeline.fit_middle(k)
        changed_result = pipeline.finish(k)
        np.testing.assert_allclose(saved_prediction.loc[:cutoff, '최종_반올림전'],
            changed_result.loc[:cutoff, '최종_반올림전'], equal_nan=True, atol=1e-7)
    finally:
        pipeline.data = saved_data
        pipeline.frames[k] = saved_frame
        pipeline.predictions[k] = saved_prediction
        pipeline.flow_cache.clear()
    checks.append('기준시각 이후 실제 수량·날씨를 100만으로 바꿔도 예측 불변')
    result = pd.DataFrame({'검증': checks, '결과': 'PASS'})
    print(f'{len(checks)}개 검증 통과')
    return result


class StrictMultistage1152(Multistage1152):
    """2024 flow: train 2023; 2025: train 2023/24 + residual24;
    2026: freeze 2023/24 base, residual24 and then residual25.
    2022 is used only to produce warm-start flow OOF for inventory training in 2023.
    """
    def __init__(self,data,config=None,flow_mode='평일·쉬는날 분리'):
        super().__init__(data,config)
        self.flow_mode=flow_mode

    @staticmethod
    def _predict(model, x, probability=False):
        if isinstance(model, list):
            return sum((Multistage1152._predict(m, x) for m in model), np.zeros(len(x)))
        if isinstance(model,VotingRegressor):
            predictions=[]
            for estimator in model.estimators_:
                guarded=x.copy()
                scaler=estimator.named_steps.get('standardscaler')
                if scaler is not None:
                    constant=np.flatnonzero(scaler.var_==0)
                    # No historical forecast archive means some weather columns were never learned.
                    # Do not expose an MLP's untrained random input weights to new forecast values.
                    if len(constant):guarded.iloc[:,constant]=scaler.mean_[constant]
                predictions.append(Multistage1152._predict(estimator,guarded))
            return np.average(np.column_stack(predictions),axis=1,weights=model.weights)
        return Multistage1152._predict(model, x, probability)

    def fit_base(self):
        d = self.data
        known = d.index[d.index < pd.Timestamp('2026-01-01')]
        # Treat counts as the hour starting at target; forecast one hour before it starts.
        basic = self.basic(known-pd.Timedelta(hours=1), known)
        basic.index = known
        oof = pd.DataFrame(index=d.index, columns=['예측_대여','예측_반납'], dtype=float)
        self.flow_protocol_audit = []
        for year in range(2023,2027):
            cutoff = pd.Timestamp(year=year,month=1,day=1)
            for rest in (False,True):
                if self.flow_mode=='통합' and rest:
                    for label in ['대여수','반납수']:
                        self.flow[(year,True,label)]=self.flow[(year,False,label)]
                        self.flow_error[(year,True,label)]=self.flow_error[(year,False,label)]
                    continue
                cols = list(dict.fromkeys(WEEKDAY_BASE+REST_BASE)) if self.flow_mode=='통합' else self.base_columns(rest)
                kinds = np.ones(len(known),bool) if self.flow_mode=='통합' else self.is_rest(known)==rest
                years = known.year==2022 if year==2023 else known.year==2023 if year==2024 else known.year.isin([2023,2024])
                train = known[kinds & years]
                # The Jan 1 00:00 interval would have been forecast before the yearly model existed.
                hold = known[kinds & (known.year==year) & (known-pd.Timedelta(hours=1)>=cutoff)]
                for label,out in [('대여수','예측_대여'),('반납수','예측_반납')]:
                    if year==2026:
                        base = self.flow[(2025,rest,label)]
                    else:
                        base = self._fit(_regressor(self.config),basic.loc[train,cols],d.loc[train,label],f'엄격①{label}-{rest}',cutoff)
                    self.flow[(year,rest,label)] = base
                    corrections = []
                    if year==2025:
                        rt = known[kinds & (known.year==2024)]
                        residual = d[label]-oof[out]
                        correction = self._fit(_regressor(self.config),basic.loc[rt,cols],residual.reindex(rt),f'엄격①잔차24-{label}-{rest}',cutoff)
                        if correction is not None:corrections.append(correction)
                    elif year==2026:
                        corrections = list(self.flow_error[(2025,rest,label)])
                        rt = known[kinds & (known.year==2025)]
                        residual = d[label]-oof[out]
                        correction = self._fit(_regressor(self.config),basic.loc[rt,cols],residual.reindex(rt),f'엄격①추가잔차25-{label}-{rest}',cutoff)
                        if correction is not None:corrections.append(correction)
                    self.flow_error[(year,rest,label)] = corrections
                    if len(hold):
                        prediction = self._predict(base,basic.loc[hold,cols])+self._predict(corrections,basic.loc[hold,cols])
                        oof.loc[hold,out] = np.maximum(0,prediction)
                    self.flow_protocol_audit.append({'예측연도':year,'종류':'통합' if self.flow_mode=='통합' else '쉬는날' if rest else '평일','target':label,
                        '기본학습연도':','.join(map(str,sorted(set(train.year)))),'잔차단계수':len(corrections)})
            if year>=2024:
                qx = basic.join(oof)
                for rest in (False,True):
                    train = known[(known.year>=2023)&(known<cutoff)&(self.is_rest(known)==rest)]
                    train = train[d['수량'].reindex(train).notna() & oof['예측_대여'].reindex(train).notna()]
                    cols=self.base_columns(rest)+['예측_대여','예측_반납']
                    self.quantity[(year,rest)]=self._fit(_seven_voting(self.config),qx.loc[train,cols],d.loc[train,'수량'],f'엄격②Voting-{rest}',cutoff)
            print(f'엄격 연도 분리 기본모델 완료: {year}',flush=True)
        self.flow_oof=oof
        return self

    def forecast_base(self,origins,k):
        origins=pd.DatetimeIndex(origins);targets=origins+pd.Timedelta(hours=k)
        x=self.basic(origins,targets)
        rents=np.full(len(x),np.nan);returns=rents.copy();qty=rents.copy()
        for year in sorted(set(origins.year)):
            model_year=min(year,2026)
            if model_year<2024:continue
            for rest in (False,True):
                pos=np.flatnonzero((origins.year==year)&(self.is_rest(targets)==rest))
                if not len(pos):continue
                flow_cols=list(dict.fromkeys(WEEKDAY_BASE+REST_BASE)) if self.flow_mode=='통합' else self.base_columns(rest)
                for label,dest in [('대여수',rents),('반납수',returns)]:
                    p=self._predict(self.flow[(model_year,rest,label)],x.iloc[pos][flow_cols])
                    p+=self._predict(self.flow_error[(model_year,rest,label)],x.iloc[pos][flow_cols])
                    dest[pos]=np.maximum(0,p)
                qx=x.iloc[pos].copy();qx['예측_대여'],qx['예측_반납']=rents[pos],returns[pos]
                qty[pos]=np.maximum(0,self._predict(self.quantity[(model_year,rest)],qx[self.base_columns(rest)+['예측_대여','예측_반납']]))
        x['예측_대여'],x['예측_반납'],x['ŷ']=rents,returns,qty
        return x

def validate_flows(data, directory):
    """True one-hour-before-interval-start predictions. Flow truth matures at interval end.
    No historical forecast vintages: all future weather inputs stay unknown.
    """
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True)
    helper=Multistage1152(data,MultiConfig(trees=40,max_fit_rows=4000))
    targets=data.index[(data.index.year>=2023)&(data.index.year<=2025)]
    origins=targets-pd.Timedelta(hours=1)
    features=helper.basic(origins,targets);features.index=targets
    pooled=list(dict.fromkeys(WEEKDAY_BASE+REST_BASE))
    result=[];audit=[]
    for mode in ['통합','평일·쉬는날 분리']:
        partitions=[None] if mode=='통합' else [False,True]
        for label in ['대여수','반납수']:
            for rest in partitions:
                cols=pooled if rest is None else helper.base_columns(rest)
                kind=np.ones(len(targets),bool) if rest is None else helper.is_rest(targets)==rest
                train23=targets[kind & (targets.year==2023)]
                valid24=targets[kind & (targets.year==2024) & (origins>=pd.Timestamp('2024-01-01'))]
                train2324=targets[kind & targets.year.isin([2023,2024])]
                valid25=targets[kind & (targets.year==2025) & (origins>=pd.Timestamp('2025-01-01'))]
                cfg=helper.config
                b23=helper._fit(_regressor(cfg),features.loc[train23,cols],data.loc[train23,label],f'{mode}-{label}-2023','2024-01-01 01:00')
                p24=np.maximum(0,helper._predict(b23,features.loc[valid24,cols]))
                e24=data.loc[valid24,label].to_numpy()-p24
                r24=helper._fit(_regressor(cfg),features.loc[valid24,cols],e24,f'{mode}-{label}-잔차24','2025-01-01 01:00')
                b25=helper._fit(_regressor(cfg),features.loc[train2324,cols],data.loc[train2324,label],f'{mode}-{label}-2023_2024','2025-01-01 01:00')
                p25=np.maximum(0,helper._predict(b25,features.loc[valid25,cols]))
                corrected25=np.maximum(0,p25+helper._predict(r24,features.loc[valid25,cols]))
                for year,idx,base,static in [(2024,valid24,p24,p24),(2025,valid25,p25,corrected25)]:
                    y=data.loc[idx,label].to_numpy(float)
                    residual=y-static
                    mature=pd.DatetimeIndex(idx)+pd.Timedelta(hours=1)
                    sample_origins=pd.DatetimeIndex(idx)-pd.Timedelta(hours=1)
                    history=pd.Series(residual,index=mature).reindex(data.index)
                    online_x=features.loc[idx,cols].copy();online_x.index=sample_origins
                    online_x['기본예측']=base;online_x['고정보정예측']=static
                    online_x['확정된최근오차']=history.reindex(sample_origins).to_numpy()
                    online_x['24시간오차']=history.rolling(24,min_periods=1).mean().reindex(sample_origins).to_numpy()
                    online_x['7일오차']=history.rolling(168,min_periods=1).mean().reindex(sample_origins).to_numpy()
                    group=idx.hour
                    correction,_=delayed_ridge(online_x,residual,mature,group,alpha=15.)
                    adaptive=np.maximum(0,static+correction)
                    for stage,pred in [('기본',base),('24년 잔차 적용',static),('추가 시간순 잔차학습',adaptive)]:
                        if year==2024 and stage=='24년 잔차 적용':continue
                        frame=pd.DataFrame({'모드':mode,'target':label,'연도':year,'단계':stage,
                            '기준시각':sample_origins,'대상시각':idx,'정답확정시각':mature,
                            '종류':np.where(helper.is_rest(idx),'쉬는날','평일'),'실제':y,'예측':pred})
                        frame['절대오차']=abs(frame['실제']-frame['예측'])
                        result.append(frame)
                audit.append({'모드':mode,'target':label,'종류':'통합' if rest is None else '쉬는날' if rest else '평일',
                    '2024기본학습':'2023','2025기본학습':'2023,2024','2025잔차학습':'2024 OOF',
                    '2025추가학습':'정답확정 이후 온라인 갱신','2022포함':False})
    result=pd.concat(result,ignore_index=True).dropna(subset=['실제','예측'])
    result['시간']=result['대상시각'].dt.hour;result['월']=result['대상시각'].dt.month
    result['분기']=result['대상시각'].dt.quarter
    keys=['모드','target','연도','단계']
    summary=result.groupby(keys,observed=True)['절대오차'].agg(행수='size',MAE='mean').reset_index()
    for name,extra in [('시간대',['시간']),('월',['월']),('분기',['분기']),('월_시간대',['월','시간']),('분기_시간대',['분기','시간'])]:
        g=result.groupby(keys+extra,observed=True)['절대오차'].agg(행수='size',MAE='mean').reset_index()
        g.to_csv(directory/f'대여반납_MAE_{name}.csv',index=False,encoding='utf-8-sig')
    result.to_csv(directory/'대여반납_시간별예측.csv',index=False,encoding='utf-8-sig')
    summary.to_csv(directory/'대여반납_MAE_요약.csv',index=False,encoding='utf-8-sig')
    pd.DataFrame(audit).to_csv(directory/'대여반납_엄격분리_감사.csv',index=False,encoding='utf-8-sig')
    # Correlation of measured weather with observed demand, not forecast accuracy or causation.
    correlations=[]
    for label in ['대여수','반납수','수량']:
        for weather in WEATHER:
            pairs=data.loc['2023':'2025',[label,weather]].dropna()
            correlations.append({'target':label,'feature':weather,'표본수':len(pairs),
                'Pearson':pairs[label].corr(pairs[weather]) if len(pairs)>2 and pairs[weather].nunique()>1 else np.nan,
                'Spearman':pairs[label].corr(pairs[weather],method='spearman') if len(pairs)>2 and pairs[weather].nunique()>1 else np.nan,
                '주의':'원본 날씨는 관측·재분석·계산값 혼합. 동시상관이며 예보 성능이나 인과관계가 아님'})
    pd.DataFrame(correlations).to_csv(directory/'기존날씨_feature_상관.csv',index=False,encoding='utf-8-sig')
    return summary


def load_project_data(extra_closed_days=()):
    """새 프로젝트 Data/1152의 원천·정시 관측을 모델 입력으로 정리합니다."""
    from .공통설정 import local_time
    data=load_multistage_data(DATA,extra_closed_days)
    path=DATA/'1152_실시간_관측.csv'
    if path.exists():
        actual=_read_csv(path)
        actual=actual.loc[pd.to_numeric(actual['대여소번호'],errors='coerce').eq(1152)].copy()
        times=actual['일시'].combine_first(actual['시간슬롯']) if '일시' in actual and '시간슬롯' in actual else actual['일시' if '일시' in actual else '시간슬롯']
        actual.index=times.map(local_time)
        actual=actual.loc[~actual.index.duplicated(keep='first')]
        actual=actual.loc[actual.index==actual.index.floor('h')]
        if len(actual):
            data=data.reindex(pd.date_range(data.index.min(),max(data.index.max(),actual.index.max()),freq='h'))
            data['수량']=pd.to_numeric(actual['대여가능수량'],errors='coerce').combine_first(data['수량'])
    path=DATA/'1152_test_날씨_관측.csv'
    if path.exists():
        observed=_read_csv(path)
        column='일시' if '일시' in observed else '관측시각'
        observed.index=observed[column].map(local_time)
        observed=observed.loc[~observed.index.duplicated(keep='first')]
        for column in WEATHER:
            if column in observed:data[column]=pd.to_numeric(observed[column],errors='coerce').combine_first(data[column]).reindex(data.index)
    data.index.name='일시'
    calendar=holidays.country_holidays('KR',years=range(data.index.min().year,data.index.max().year+2),observed=True)
    data['공휴일']=data.index.normalize().isin(pd.to_datetime(list(calendar)))
    data['회사휴무']=data.index.normalize().isin(pd.to_datetime(list(extra_closed_days)))
    data['쉬는날']=(data.index.day_of_week>=5)|data['공휴일']|data['회사휴무']
    data.attrs['extra_closed_days']=tuple(extra_closed_days)
    return data


def load_project_forecast():
    from .공통설정 import local_time
    path=DATA/'1152_test_날씨_예보.csv'
    if not path.exists():return pd.DataFrame(columns=['발표시각','예보시각']+WEATHER)
    frame=_read_csv(path)
    for column in ('발표시각','예보시각','가용시각','공식발표시각'):
        if column in frame:frame[column]=frame[column].map(local_time)
    if '발표시각' not in frame:frame['발표시각']=frame['가용시각']
    if '가용시각' in frame:frame['발표시각']=frame[['발표시각','가용시각']].max(axis=1)
    return frame


def comparison(prediction,data):
    result=prediction.copy()
    result['실제대수']=pd.to_datetime(result['목표시각']).map(data['수량'])
    result=result.loc[result['실제대수'].notna()].copy()
    result['절대오차']=(result['예측대수']-result['실제대수']).abs()
    result['오차율(%)']=result['절대오차']/result['실제대수'].replace(0,np.nan)*100
    return result
