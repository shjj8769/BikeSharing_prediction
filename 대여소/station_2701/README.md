# 2701 마곡나루역 5번 출구 뒤편

작업일 2026-12-10 · 작업자 최현준

2728과 같은 방식으로 별도 갱신 프로세스가 실측·기상·예측을 SQLite에 저장한다. 앱 조회 API는 저장된 결과를 읽는다. 기존 `model.joblib`으로 1~48시간 뒤 대여 가능 수량을 예측한다.

| 파일 | 역할 |
|---|---|
| `api.py`, `__init__.py` | 공유 서버에 연결할 FastAPI 라우터 및 갱신 프로세스 진입점 |
| `update.py` | 갱신을 한 번 실행하거나 별도 프로세스로 반복 실행 |
| `Note/갱신.py` | 수량·기상·예측 갱신과 누락 실측 복구 |
| [Note/2701_모델_feature_정리.md](Note/2701_모델_feature_정리.md) | 실제 학습 산출물과 운영 입력을 정리한 문서 |
| `app.py` | 이전에 추가한 실시간 요청형 WSGI API |

## 프로젝트 루트에서 실행

```sh
python -m pip install -r 2701_station/requirements.txt
python 2701_station/update.py
python -m uvicorn 2701_station.api:app --host 127.0.0.1 --port 8701
```

`update.py --repeat`는 시작 즉시 한 번 실행하고 이후 매시 10분에 갱신한다. `AUTO_UPDATE=1`로 ASGI 서버를 한 프로세스로 실행하면 서버가 갱신 프로세스를 시작하고 종료한다. 기존 macOS 수집기를 계속 사용하는 환경에서는 API만 실행하면 된다.

| 조회 주소 | 내용 |
|---|---|
| `GET /2701/now` | 최근 실측 대수와 관측 시각 |
| `GET /2701/history?hours=168` | 최근 실측 이력. 최대 336시간 |
| `GET /2701/prediction` | 완전히 저장된 최신 발행분의 48시간 예측 |

공유 서버에서는 `importlib.import_module("2701_station")`으로 패키지를 불러온 뒤 `app.include_router(station.router, prefix="/2701")`으로 등록한다. 서버의 lifespan에서 `station.start_update()`를 호출하면 별도 갱신 프로세스를 얻는다. 서버 종료 시 해당 프로세스를 종료한다.

`STATION_2701_DATABASE`로 DB 경로를 바꿀 수 있다. 기본 경로는 `Data/2701_hourly_runtime/observations.sqlite3`이다. 갱신에는 서버의 `.env` 또는 환경 변수 `KMA_SERVICE_KEY`가 필요하다. `SEOUL_BIKE_HISTORY_API_KEY`가 있으면 최근 누락 실측을 시간대별 API로 복구한다. `--backfill-hours 0`으로 복구만 끌 수 있다.

## 로컬 자료 연결

- [최종 학습·검증 노트북](../Note/따릉이/2701따릉이%20최종.ipynb)
- [2701 DB 정리](../2701_정류장_DB_정리.md)
- 운영 의존성은 `Data/2701_hourly_runtime/`의 `collect.py`, `kma_weather.py`, `replay_7days.py`, `model.joblib`이다.
