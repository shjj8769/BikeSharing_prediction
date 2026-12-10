# 작성일 2026 - 12 - 10
# 작성자 - 신현진
# (2728 코드를 복사해 2733 마곡13단지 정문 앞용으로 바꿈)
# 기상청 API허브에서 날씨를 받아 train과 같은 컬럼·단위의 CSV로 저장
#   실행:  python 날씨_API.py        (인증키는 대여소/.env 파일에 적어 둠)
#   ① 지나간 날씨(관측): AWS 시간통계(awsh) + 지상관측 일자료(kma_sfcdd, 적설)     ② 앞으로 48시간(예보): 단기예보(nph-dfs_shrt_grd)
import os, re, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import pandas as pd
import requests

# ── 여기만 바꾸면 됩니다 ──────────────────────────────
시작, 끝 = '2026-12-01 00:00', '2026-12-09 13:00'      # 관측 기간 (출퇴근 강수 합계를 위해 첫날은 0시부터)
예보발표 = '2026-12-09 11:00'                           # 단기예보 발표 시각 (2·5·8·11·14·17·20·23시)
예보끝 = '2026-12-11 23:00'
서울, 강서 = 108, 404                                  # 관측소 번호 (기온 = 강서, 나머지 = 서울.  train과 같음)
격자X, 격자Y = 58, 126                                 # 단기예보 격자: 강서구 마곡 근처
폴더 = Path(__file__).resolve().parents[3] / 'Data' / '2733'        # 수정일 2026 - 12 - 09 / 수정자 - 신현진 (데이터 위치 변경: project/Data/2733)
# ─────────────────────────────────────────────────────
주소 = 'https://apihub.kma.go.kr/api/typ01'
열순서 = ['기온', '체감온도', '시간강수량(mm)', '적설깊이(cm)', '풍속(m/s)', '상대습도(%)']       # train과 같은 순서

def 호출(경로, 인증키, 멈춤=True, **값):
    """API를 부름. 서버가 바쁘면 다시 시도하고, 오류 메시지에 인증키가 보이지 않게 함"""
    오류 = ''
    for 번 in range(5 if 멈춤 else 1):
        try:
            r = requests.get(주소 + 경로, params=값 | {'help': 0, 'authKey': 인증키}, timeout=20)
            if r.status_code == 200 and not r.content.lstrip().startswith(b'{'): return r.content.decode('euc-kr', errors='replace')
            오류 = f"{r.status_code} {r.content.decode('utf-8', errors='replace').strip()[:150].replace(인증키, '***')}"
            if r.status_code in (401, 403): break
        except requests.RequestException as e: 오류 = type(e).__name__
        if 멈춤: time.sleep(3 * (번 + 1))
    if not 멈춤: return ''
    raise SystemExit(f'기상청 오류 ({경로}): {오류}')
def 표로(글): return pd.DataFrame([x.split() for x in 글.splitlines() if x[:1].isdigit()])

def 체감온도(기온, 풍속, 습도):
    """train의 체감온도에 맞춘 식: 10℃ 이하·바람 1.3m/s 이상은 기상청 겨울식(train과 같음), 나머지는 비슷한 식"""
    v = (풍속 * 3.6) ** 0.16
    겨울 = 13.12 + 0.6215 * 기온 - 11.37 * v + 0.3965 * v * 기온
    약한바람 = 기온 + 0.33 * 습도 / 100 * 6.105 * np.exp(17.27 * 기온 / (237.7 + 기온)) - 4
    tw = 기온 * np.arctan(0.151977 * (습도 + 8.313659) ** 0.5) + np.arctan(기온 + 습도) - np.arctan(습도 - 1.67633) + 0.00391838 * 습도 ** 1.5 * np.arctan(0.023101 * 습도) - 4.686035
    여름 = -0.2442 + 0.55399 * tw + 0.45535 * 기온 - 0.0022 * tw ** 2 + 0.00278 * tw * 기온 + 3
    return np.where(기온 > 10, 여름, np.where(풍속 >= 1.3, 겨울, 약한바람))

def 관측받기(인증키, 시작=시작, 끝=끝):
    시각들 = pd.date_range(시작, 끝, freq='h')
    def 관측소(곳):                                                   # awsh 칸: 0시각 1관측소 2기온 3풍향 4풍속 5일강수 6한시간강수 7습도
        d = 표로(호출('/url/awsh.php', 인증키, tm1=f'{시각들[0]:%Y%m%d%H%M}', tm2=f'{시각들[-1]:%Y%m%d%H%M}', tm=f'{시각들[-1]:%Y%m%d%H%M}', stn=곳)).apply(pd.to_numeric, errors='coerce')
        d.index = pd.to_datetime(d[0].astype('int64').astype(str), format='%Y%m%d%H%M'); return d.where(d > -50).groupby(level=0).first().reindex(시각들)
    g, o = 관측소(강서), 관측소(서울); w = pd.DataFrame({'기온': g[2], '풍속강서': g[4], '풍속(m/s)': o[4], '상대습도(%)': o[7], '시간강수량(mm)': o[6]}); w.index.name = '일시'
    for c in w.columns[1:]: w.loc[w[c] < 0, c] = np.nan               # 기온 말고는 0보다 작으면 관측 없음
    def 하루적설(날):                                                  # 지상관측 일자료의 최심적설(cm).  눈이 없으면 -9 → 0
        줄 = [x for x in 호출('/url/kma_sfcdd.php', 인증키, 멈춤=False, tm=f'{날:%Y%m%d}', stn=서울).splitlines() if x[:1].isdigit()]
        if 줄: return max(float(줄[0].rstrip(',= ').split(',')[-7]), 0)
        return 0.0 if w.loc[w.index.normalize() == 날, '기온'].min() >= 2 else np.nan      # 서버가 응답하지 않은 날: 종일 2도 이상이면 쌓인 눈 없음으로 봄
    w['적설깊이(cm)'] = w.index.normalize().map({날: 하루적설(날) for 날 in w.index.normalize().unique()})
    w['체감온도'] = 체감온도(w['기온'], w['풍속강서'], w['상대습도(%)']); w['체감온도'] = w['체감온도'].where(w[['기온', '풍속강서', '상대습도(%)']].notna().all(axis=1))
    return w[열순서].round(2)

def 예보받기(인증키, 발표=예보발표, 처음=None, 끝=예보끝, 쌓인눈=0.0):
    시각들 = pd.date_range(처음 or pd.Timestamp(발표) + pd.Timedelta(hours=1), 끝, freq='h'); 항목 = {'TMP': '기온', 'WSD': '풍속(m/s)', 'REH': '상대습도(%)', 'PCP': '시간강수량(mm)', 'SNO': '새눈',
                                                                                     'PTY': '강수형태'}   # 수정일 2026 - 12 - 10 / 수정자 - 신현진 (강수형태 추가)
    def 한칸(tv):
        v = re.findall(r'-?\d+\.\d+', 호출('/cgi-bin/url/nph-dfs_shrt_grd', 인증키, 멈춤=False, tmfc=f'{pd.Timestamp(발표):%Y%m%d%H}', tmef=f'{tv[0]:%Y%m%d%H}', vars=tv[1]))
        if len(v) != 149 * 253: return np.nan
        x = float(v[(격자Y - 1) * 149 + 격자X - 1]); return np.nan if x < -50 else x
    일 = [(t, v) for t in 시각들 for v in 항목]
    받은 = {}
    for 회 in range(8):                                                # 못 받은 칸만 다시
        남은 = [x for x in 일 if np.isnan(받은.get(x, np.nan))]
        if not 남은: break
        print(f'예보 {회 + 1}회째: {len(남은)}칸 남음', flush=True)
        with ThreadPoolExecutor(2) as 일꾼: 받은.update(zip(남은, 일꾼.map(한칸, 남은)))
    값 = [받은[x] for x in 일]
    w = pd.DataFrame({n: pd.Series([x for (t, a), x in zip(일, 값) if a == v], 시각들) for v, n in 항목.items()}); w.index.name = '일시'
    # 수정일 2026 - 12 - 10 / 수정자 - 신현진 (1mm 미만 비를 0mm로 넣던 문제 수정)
    # 격자 예보의 강수량(PCP)은 1mm 미만이면 0으로 나옴 → 강수형태(PTY)가 비/눈(1 이상)인데 0이면 약한 비 0.5mm로 넣음
    # (12-10: 강수형태=비, 강수량=0 예보였는데 실제로 01~15시 0.1~1.4mm 비가 옴)
    w.loc[(w['강수형태'] > 0) & (w['시간강수량(mm)'] == 0), '시간강수량(mm)'] = 0.5
    w['적설깊이(cm)'] = 쌓인눈 + w['새눈'].cumsum()                      # 예보는 1시간에 새로 오는 눈(cm) → 더해서 쌓인 눈(cm)
    w['체감온도'] = 체감온도(w['기온'], w['풍속(m/s)'], w['상대습도(%)'])
    return w[열순서].round(2)

# 수정일 2026 - 12 - 09 / 수정자 - 신현진 (.env를 대여소/.env로 옮겨서 위 폴더까지 찾도록 변경)
def 인증키읽기():
    for 폴더 in Path(__file__).resolve().parents[:3]:                  # Note/ → 2733/ → 대여소/ 순서로 .env 찾기
        파일 = 폴더 / '.env'
        for 줄 in (파일.read_text(encoding='utf-8-sig').splitlines() if 파일.exists() else []):
            이름, _, 값 = 줄.split(' #')[0].partition('=')              # 뒤에 적은 # 설명은 무시
            if 이름.strip() == 'KMA_API_KEY' and 값.strip(): return 값.strip().strip('"')
    return os.environ.get('KMA_API_KEY', '').strip()

if __name__ == '__main__':
    인증키 = 인증키읽기()
    if not 인증키: raise SystemExit('대여소/.env 파일의 KMA_API_KEY= 뒤에 인증키를 붙여넣고 저장해 주세요.')
    def 저장(이름, w):
        파일 = 폴더 / f'2733_test_날씨_{이름}.csv'; w.to_csv(파일, encoding='utf-8-sig')      # 빈칸은 평균으로 채우지 않음
        print(f'[{이름}] {w.index[0]} ~ {w.index[-1]}  {len(w)}시간, 빈칸 {w.isna().sum().to_dict()}\n{w.describe().loc[["min", "mean", "max"]].round(1).to_string()}\n저장: {파일}', flush=True)
    관측 = 관측받기(인증키); 저장('관측', 관측)
    저장('예보', 예보받기(인증키, 처음=pd.Timestamp(끝) + pd.Timedelta(hours=1), 쌓인눈=관측['적설깊이(cm)'].dropna().iloc[-1]))
