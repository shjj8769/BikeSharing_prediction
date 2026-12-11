# 5052 마곡역 7번 출구 예측 API 사용법

5052번 대여소의 실제 수량과 앞으로 48시간의 예측값을 조회합니다. 서버의 갱신 프로세스가 예측을 CSV로 저장하고, GET API는 저장된 결과를 읽습니다.

## 서버 실행

`BikeSharing_prediction` 프로젝트 루트에서 실행합니다.

```powershell
cd 대여소
python main.py
```

기본 주소는 `http://localhost:8000`입니다. 브라우저에서 `http://localhost:8000/docs`를 열면 요청을 직접 실행할 수 있습니다. 기본 설정으로 서버를 시작하면 2728과 5052의 자동 갱신도 시작합니다.

저장된 CSV 조회만 테스트하려면 같은 PowerShell에서 서버를 아래와 같이 시작합니다. 이 설정에서는 두 대여소의 자동 갱신이 모두 꺼집니다.

```powershell
$env:AUTO_UPDATE = "0"
python main.py
```

자동 갱신이나 수동 수집에 필요한 인증키는 프로젝트 루트, `대여소/`, 또는 `station_5052/`의 `.env`에 설정합니다. 5052 폴더에 가까운 설정을 우선 읽습니다.

| 환경 변수 | 용도 |
|---|---|
| `SEOUL_API_KEY` | 서울 열린데이터광장 따릉이 수량 수집 |
| `KMA_API_KEY` | 기상청 API허브 격자 관측 및 특보 조회 |

## API 호출

모든 시각은 한국시간입니다. `count`의 단위는 대입니다.

| GET 경로 | 반환 데이터 |
|---|---|
| `/5052/now` | `station`, `name`, `time`, `count`, `docks`, `lat`, `lon` |
| `/5052/history?hours=168` | 마지막 기록 시각부터 최근 168시간의 `items[{time, count}]`. `hours`는 1~336 범위 |
| `/5052/prediction` | `station`, `base_time`, 시간별 예측 48개의 `items` |

```powershell
Invoke-RestMethod 'http://localhost:8000/5052/now'
(Invoke-RestMethod 'http://localhost:8000/5052/history?hours=24').items
$forecast = Invoke-RestMethod 'http://localhost:8000/5052/prediction'
$forecast.base_time
$forecast.items | Select-Object -First 5
```

예측 항목에는 대상 시각 `time`, 기준 시각부터의 시간 차이 `hours_ahead`, 평일·주말 구분 `day_type`, 모델 이름 `model`, 정수로 반올림한 예측 수량 `count`가 들어갑니다. `base_time`은 예측에 사용한 실제 수량의 기준 시각입니다.

## 수동 갱신과 재현

아래 명령은 프로젝트 루트에서 실행합니다.

```powershell
# 실시간 수량 수집 → 기상청 조회 → 48시간 예측
python "대여소/station_5052/Note/갱신.py"

# 이미 저장된 최신 실제 수량으로 예측
python "대여소/station_5052/Note/예측_만들기.py"

# 저장된 수량 기록에서 기준 시각을 지정해 예측
python "대여소/station_5052/Note/예측_만들기.py" "2026-12-08 20:00"
```

시각을 지정하면 해당 정시의 5052번 수량 기록이 필요합니다. 수동 예측에 성공하면 운영용 예측 CSV가 새 결과로 교체됩니다. 과거 시각을 재현하면 API도 그 과거 기준 시각의 결과를 조회하게 됩니다.

## 예측에 사용하는 입력

2023년 기본 보팅 모델과 2026년 `7stations_recent7days1.csv`로 학습한 1차 잔차 모델을 사용합니다.

- 기준 관측 컬럼은 30개입니다. 기상청의 풍향·체감온도·60분 강수량·적설·특보에 수량, 달력, 정책, 지역 변수 등을 붙입니다. 대여·반납 건수는 저장된 보조 모델로 계산합니다.
- 기본 보팅에는 대상 시각의 월·시간·요일을 변환한 컬럼 6개를 더해 36개를 입력합니다. 잔차 모델에는 해당 시각의 기본 보팅 예측을 포함한 37개를 입력합니다.
- 첫 시간의 직전 수량은 기준 시각의 실제 수량입니다. 다음 시간부터는 바로 전 시간의 기본 보팅 예측을 입력합니다. 각 시간의 최종 수량은 그 시간의 기본 보팅 예측에 1차 예측 잔차를 더한 값이며, 음수는 0으로 처리합니다.

## 주요 파일과 운영 확인

| 파일 | 역할 |
|---|---|
| [api.py](api.py) | 현재 수량·최근 수량·예측 GET 응답 |
| [data.py](data.py) | 수량 CSV 읽기, 서울 따릉이 API 수집, CSV 교체 |
| [weather.py](weather.py) | 기상청 기준 시각 격자 관측과 특보 조회 |
| [predict.py](predict.py) | 입력 구성, 저장 모델 적용, 48시간 CSV 생성 |
| [update.py](update.py) | 서버 시작 시 한 번 갱신하고 이후 다음 정시 10분에 반복 |
| `뉴따릉이_2023학습_2026_1차잔차보정.joblib` | 기본 보팅, 대여·반납 모델, 1차 잔차 모델과 입력 컬럼 정보 |
| `5052_2026_48시간예측.csv` | 운영용 예측 결과. `보정예측값`에는 소수점 예측을, `예측대수`에는 API용 정수 예측을 저장 |

- 갱신에 실패하면 마지막 성공한 예측 파일이 유지됩니다. API가 `200`을 반환해도 `base_time`으로 예측 시점을 확인하세요. 예측 파일이 아직 없으면 `/5052/prediction`은 `404`를 반환합니다.
- 서울 API의 정시 수량이 아직 없으면 실시간 수량을 그 시간의 기록으로 저장합니다. 정시 관측과 엄밀히 비교할 때 참고하세요.
- 현재 기준 시각은 2026년으로 제한합니다. 이후 연도에 사용하려면 인구·세대수와 정책 입력을 갱신해야 합니다.

## Flutter에서 5052 API 연결

FastAPI 서버를 먼저 실행한 뒤 프로젝트 루트에서 앱을 시작합니다.

```powershell
# Android 에뮬레이터
flutter run --dart-define=BIKE_API_BASE_URL=http://10.0.2.2:8000

# 웹 또는 로컬 데스크톱
flutter run -d chrome --dart-define=BIKE_API_BASE_URL=http://127.0.0.1:8000
```

실제 기기에서는 기기에서 접근 가능한 서버 주소를 지정합니다. 배포 앱에서는 HTTPS 주소를 사용합니다. 주소를 생략하면 기존 시연 설정을 사용합니다.

지도와 상세 화면의 5052 수량은 `/5052/now`, 상세 화면의 1·2·3시간 예측은 `/5052/prediction`에서 읽습니다. 미연결 대여소의 수량·예측은 미확인 상태로 표시합니다. 상세의 예측 기준 시각은 API의 `base_time`입니다.
