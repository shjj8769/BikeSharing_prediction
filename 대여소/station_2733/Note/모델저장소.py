# 작성일 2026 - 12 - 10
# 작성자 - 신현진
# (2728 코드를 복사해 2733 마곡13단지 정문 앞용으로 바꿈)
# 모델 저장소: 같은 데이터로 한 번 학습한 모델은 저장해 두고, 다음 실행부터는 다시 학습하지 않고 불러옴
#   - 결과는 똑같고 시간만 줄어듦 (학습 데이터가 조금이라도 다르면 자동으로 새로 학습)
#   - 보팅(7개)은 모델이 커서(약 390MB) 최종 학습본만 저장하고, 교차검증용 모델은 예측값만 저장
#   사용:  저장소 = 모델저장소.켜기('../../../Data/2733/2733_모델저장소.joblib') → 학습·예측 → 저장소.저장()
import copy, hashlib, os, joblib
import numpy as np
from sklearn.ensemble import VotingRegressor
from lightgbm import LGBMRegressor, LGBMClassifier

def _바이트(a):
    if a is None: return b'-'
    a = np.asarray(a.to_numpy() if hasattr(a, 'to_numpy') else a)
    if a.dtype.kind == 'M': a = a.astype('int64')
    return str(a.shape).encode() + np.ascontiguousarray(a, dtype=float).tobytes()

def _키(*조각):
    h = hashlib.blake2b(digest_size=20)
    for x in 조각: h.update(x if isinstance(x, bytes) else _바이트(x)); h.update(b'|')
    return h.hexdigest()

class 저장소:
    def __init__(self, 경로):
        self.경로 = 경로; d = joblib.load(경로) if os.path.exists(경로) else {}
        self.모델, self.예측, self.보관 = d.get('모델', {}), d.get('예측', {}), d.get('보관', {})
        self.이번모델, self.이번예측, self.학습수, self.불러옴수 = set(), set(), 0, 0
        self.처음 = not d; self._원래 = {}
        for cls in (VotingRegressor, LGBMRegressor, LGBMClassifier): self._sklearn_끼우기(cls)

    # sklearn·LGBM 모델: fit / predict / predict_proba 에 저장소 끼우기
    def _sklearn_끼우기(self, cls):
        S, fit0, pred0 = self, cls.fit, cls.predict; self._원래[cls] = (fit0, pred0, getattr(cls, 'predict_proba', None)); 보팅 = cls is VotingRegressor
        def fit(m, X, y, **kw):
            k = _키(cls.__name__.encode(), repr(m.get_params(deep=False)).encode(), X, y, kw.get('sample_weight')); m._저장키 = k; S.이번모델.add(k)
            if k in S.모델: m.__dict__.update(S.모델[k] if 보팅 else copy.deepcopy(S.모델[k])); m._저장키 = k; S.불러옴수 += 1; return m
            if 보팅 and any(p.startswith(k) for p in S.예측): m._미룸 = (X, y, kw); return m      # 예측값만 저장된 교차검증 모델: 필요할 때만 학습
            S.학습수 += 1; fit0(m, X, y, **kw); S.모델[k] = m.__dict__ if 보팅 else copy.deepcopy(m.__dict__); S.모델[k]['_행수'] = len(X); return m
        def 예측함수(원래):
            def f(m, X):
                k = getattr(m, '_저장키', None)
                if not 보팅 or k is None: return 원래(m, X)
                pk = k + ':' + _키(X); S.이번예측.add(pk)
                if pk in S.예측: return S.예측[pk].copy()
                if hasattr(m, '_미룸'): X0, y0, kw = m.__dict__.pop('_미룸'); S.학습수 += 1; fit0(m, X0, y0, **kw); S.모델[k] = m.__dict__; S.모델[k]['_행수'] = len(X0)
                out = 원래(m, X); S.예측[pk] = out.copy(); return out
            return f
        cls.fit = fit; cls.predict = 예측함수(pred0)
        if self._원래[cls][2] is not None: cls.predict_proba = 예측함수(self._원래[cls][2])

    # 노트북의 오차 AI 클래스 (파이썬으로 한 줄씩 배우는 부분이 느림) → 배운 w·b 저장
    def 오차AI_끼우기(self, cls):
        if getattr(cls.fit, '_저장소', None) is self: return
        S, fit0 = self, getattr(cls.fit, '_원래', cls.fit)
        def fit(m, X, e, t):
            k = _키('오차AI'.encode(), repr((m.k, m.lr, m.lr_b, m.epoch)).encode(), X, e, t.values); S.이번모델.add(k)
            if k in S.모델: m.식 = copy.deepcopy(S.모델[k]); S.불러옴수 += 1; return m
            S.학습수 += 1; fit0(m, X, e, t); S.모델[k] = copy.deepcopy(m.식); return m
        fit._저장소, fit._원래 = self, fit0; cls.fit = fit

    def 끄기(self):
        for cls, (f, p, pp) in self._원래.items():
            cls.fit, cls.predict = f, p
            if pp is not None: cls.predict_proba = pp

    def 저장(self):
        # 이번 실행에서 쓴 것만 남김. 보팅은 종류·컬럼 수마다 가장 많은 행으로 배운 최종 모델만 (나머지는 예측값만)
        모델 = {k: v for k, v in self.모델.items() if k in self.이번모델}; 큰 = {}
        for k, v in 모델.items():
            if isinstance(v, dict) and 'estimators_' in v and 'named_estimators_' in v:
                g = (repr(v.get('weights')), v.get('n_features_in_')); 큰[g] = max(큰.get(g, (0, None)), (v['_행수'], k), key=lambda a: a[0])
        남길보팅 = {k for _, k in 큰.values()}
        모델 = {k: v for k, v in 모델.items() if not (isinstance(v, dict) and 'named_estimators_' in v) or k in 남길보팅}
        예측 = {k: v for k, v in self.예측.items() if k in self.이번예측}
        joblib.dump({'모델': 모델, '예측': 예측, '보관': self.보관}, self.경로, compress=3)
        return os.path.getsize(self.경로) / 1e6

def 켜기(경로): return 저장소(경로)
