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

## 운영 모델 생성

2026년 12월 10일, 기상청 자료로 다시 학습한 최종 운영 모델을 [model.joblib](model.joblib)로 저장했다. 시간별 대여·반납 LightGBM 모델 2개, 6시간대별 HistGradientBoosting 재고 모델 4개, 달력 보정값을 담았다. 앱 서버는 이 파일에서 학습된 모델을 불러와 최대 48시간 예측을 만든다.

## 프로젝트 루트에서 실행

```sh
git lfs pull
python -m pip install -r 대여소/station_2701/requirements.txt holidays
python 대여소/station_2701/update.py
AUTO_UPDATE=0 python 대여소/main.py
flutter run --dart-define=BIKE_API_BASE_URL=http://127.0.0.1:8000
```

개발 기기에서 백엔드에 접근할 수 있는 주소를 지정한다. Android 에뮬레이터에서는 호스트 주소로 `10.0.2.2`를 사용한다. 실제 배포에는 HTTPS 주소를 사용한다.

| 조회 주소 | 내용 |
|---|---|
| `GET /2701/now` | 최근 실측 대수와 관측 시각 |
| `GET /2701/history?hours=168` | 최근 실측 이력. 최대 336시간 |
| `GET /2701/prediction` | 저장된 최신 48시간 발행분 |

`python 대여소/station_2701/update.py`로 2701만 한 번 갱신한다. `--repeat`는 매시 10분에 반복한다. 공유 서버가 실행될 때도 갱신기가 시작되며, `AUTO_UPDATE_2701=0`이면 2701 백그라운드 갱신을 끈다. 기본 DB는 `Data/2701/observations.sqlite3`이고 `STATION_2701_DATABASE`를 지정하면 바꿀 수 있다.

기상청 키는 서버의 루트 `.env` 또는 환경 변수 `KMA_SERVICE_KEY`에 둔다. `SEOUL_BIKE_HISTORY_API_KEY`는 최근 누락 실측을 복구할 때 사용한다. 모델 바이너리는 Git LFS로 받는다.
