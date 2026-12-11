# BikeSharing_prediction
## 프로젝트 2026 / 11/ 30 ~ 2026 / 12/ 11

따릉이 대여소별 **대여가능수량 예측** 앱입니다.
대여소마다 담당자가 예측 모델과 API(FastAPI router)를 만들고, 서버 하나(`대여소/main.py`)에 모아서 Flutter 앱에서 대여소별 예측을 보여 주는 것이 목표입니다.

## 대여소와 담당자

| 대여소 번호 | 대여소 이름 | 담당 | 코드 폴더 | 데이터 폴더 | 상태 |
|---|---|---|---|---|---|
| 1152 | 마곡역교차로 | 남궁인성 | `대여소/station_1152/` | `Data/1152/` | 모델완료,API 완료 |
| 2701 | 마곡나루역 5번출구 뒤편 | 최현준 | `대여소/station_2701/` | `Data/2701/` | 모델,API 완료 |
| 2728 | 마곡나루역 3번 출구 | 신현진 | `대여소/station_2728/` | `Data/2728/` | 모델,API 완료 |
| 2733 | 마곡13단지 정문 앞 | 신현진/조민재 | `대여소/station_2733/` | `Data/2733/` | 모델,API 완료 |
| 2717 | LG유플러스 마곡사옥 | 양태건 | `대여소/station_2717/` | `Data/2717/` | 모델,API 완료 |
| 5052 | 마곡역 7번출구 | 허재영 | `대여소/station_5052/` | `Data/5052/` | 모델,API 완료 |
| 5096 | LG사이언스파크 E14동 | 김병재 | `대여소/station_5096/` | `Data/5096/` | 모델,API 완료 |

## 폴더 구조

```
BikeSharing_prediction/
├─ lib/, android/, ios/, test/   Flutter 앱 (상태관리 GetX)
├─ pubspec.yaml
├─ Data/                          ← 데이터 (csv, 모델 파일)
│  ├─ 2728/
│  └─ <대여소 번호>/
└─ 대여소/                        ← FastAPI 서버
   ├─ main.py                    서버 진입점: 각 대여소 router를 모아서 연결
   ├─ .env                       인증키 (GitHub에 안 올라감, 각자 만들기)
   ├─ station_2728/              ← station_<대여소 번호>
   │  ├─ __init__.py             router 내보내기 (main.py가 불러감)
   │  ├─ api.py                  GET API (/2728/now, /2728/history, /2728/prediction)
   │  ├─ update.py               서버가 켜질 때 실시간 갱신 시작 (선택)
   │  ├─ README.md               이 대여소 설명 (파일 목록, 실행 방법)
   │  └─ Note/                   모델 노트북, 수집·예측 코드
   └─ station_<내 대여소 번호>/   ← 각자 여기에 추가
```

- 폴더 이름을 `station_<번호>`로 하는 이유: Python에서 숫자로 시작하는 폴더는 `from 2728 import ...`처럼 불러올 수 없기 때문입니다.
- 데이터는 `Data/<번호>/`에, 코드는 `대여소/station_<번호>/`에 둡니다.

## 각자 올리는 규칙

1. **자기 코드는 `대여소/station_<맡은 번호>/`, 자기 데이터는 `Data/<맡은 번호>/` 안에만 둡니다.**
   다른 사람 폴더나 Flutter 앱 파일은 고치지 않습니다. 고쳐야 하면 먼저 이야기합니다.
2. **모든 코드 파일 첫 줄에 작성일과 작성자를 주석으로 씁니다.**
   ```python
   # 작성일 2026 - 12 - 09
   # 작성자 - 신현진
   ```
   다른 사람 파일을 고칠 때는 고친 곳 근처에 `# 수정일 ... / 수정자 - 이름 (무엇을 고쳤는지)`를 남깁니다.
3. 코드에서 데이터는 상대 경로로 읽습니다. 그래야 누구 컴퓨터에서든 그대로 실행됩니다.
   - `대여소/station_<번호>/api.py`에서: `Path(__file__).resolve().parents[2] / "Data" / "<번호>"`
   - `대여소/station_<번호>/Note/`의 노트북에서: `../../../Data/<번호>/파일이름`
4. 폴더마다 **`README.md`**를 둡니다. 들어갈 내용:
   - 파일별 용도
   - 실행 순서와 걸리는 시간
   - 사용한 Python·라이브러리 버전
   - API 주소와 응답 형식 (몇 시간 뒤까지, 필드 이름)
   - 예시: [`대여소/station_2728/README.md`](대여소/station_2728/README.md)
5. **올리지 않는 파일**
   - 100MB가 넘는 파일 (GitHub 제한). 학습한 모델 파일(`*.joblib`)은 `.gitignore`에 있어서 자동으로 빠집니다. 따로 전달합니다.
     1152의 기존 모델은 `대여소/station_1152/model.joblib`에 두며 Git 포함 대상입니다.
   - 인증키 같은 비밀 정보 (`.env`). `.gitignore`에 있어서 자동으로 빠집니다.
   - 50MB가 넘는 파일은 올라가지만 경고가 뜹니다. 가능하면 줄여 주세요.

## 내 대여소 API를 서버에 연결하는 방법

참고 저장소(`python/FastAPI`)와 같은 방식입니다. `main.py`에는 코드를 넣지 않고, 각자 폴더의 router를 **불러오고 연결하는 줄만** 추가합니다.

1. `대여소/station_<번호>/api.py`에 router와 GET API를 만듭니다.
   ```python
   # 작성일 2026 - 12 - 09
   # 작성자 - 이름
   from fastapi import APIRouter

   router = APIRouter()

   @router.get("/now", summary="<번호> 현재 대여가능수량")
   def now():
       ...
   ```
2. `대여소/station_<번호>/__init__.py`에서 router를 내보냅니다.
   ```python
   # 작성일 2026 - 12 - 09
   # 작성자 - 이름
   from .api import router
   ```
3. `대여소/main.py`에 두 줄을 추가합니다. (주석으로 최초 작업자 표시)
   ```python
   from station_<번호> import router as station_<번호>_router    # 라우터 파일 최초 작업자 : 이름

   # <번호> <대여소 이름> router: ... 를 /<번호> 하위 경로로 연결합니다.
   # 라우터 파일 최초 작업자 : 이름 (station_<번호>/api.py)
   app.include_router(station_<번호>_router, prefix="/<번호>", tags=["<번호> <대여소 이름>"])
   ```
4. 서버를 켜고 http://192.168.20.63:8000/docs 에서 내 API가 보이는지 확인합니다.

## 서버 실행

```powershell
cd 대여소
python main.py                       # API 서버 + 실시간 갱신(매시간)
$env:AUTO_UPDATE = "0"; python main.py   # 갱신 없이 API만
```
- 문서(Swagger): http://192.168.20.63:8000/docs
- `대여소/.env`에 필요한 키: `KMA_API_KEY`(기상청 API허브), `SEOUL_API_KEY`(서울 열린데이터광장)

## 올리는 방법 (main에 바로 push하지 않기)

```powershell
git switch main
git pull                                   # 최신 main 받기
git switch -c station-<대여소번호>           # 내 브랜치 만들기 (예: station-2717)

# 대여소/station_<대여소번호>/ 와 Data/<대여소번호>/ 에 파일 추가

git add 대여소/station_<대여소번호> Data/<대여소번호>
git commit -m "<대여소번호> 모델과 API 추가"
git push -u origin station-<대여소번호>
```

push한 뒤 GitHub에서 **Pull request**를 만들고, 리뷰를 받은 뒤 merge합니다.
merge가 끝난 것을 확인한 뒤에 브랜치를 지웁니다.

## 공통 데이터

- `7stations_recent7days*.csv`, `연도별 시간대별 대여가능수량` 파일에는 7개 대여소가 모두 들어 있습니다. 지금은 `Data/2728/`에 있으니 필요한 대여소 번호만 골라 쓰면 됩니다.
- `Data/2728/7stations_realtime.csv`: 서버가 매시간 받아 붙이는 8개 대여소 실시간 수량입니다. (`station_2728/Note/수량_API.py`)
- 대여·반납 기록 파일은 대여소마다 따로 준비해야 합니다. 지금은 2728만 있습니다.

### 프런트 실행

프로젝트 루트의 `.env`에 네이버 지도 Mobile Dynamic Map 인증용 `NAVER_MAP_CLIENT_ID`를 설정합니다. 기존 설정에서는 `NAVER_CLIENT_ID`도 읽습니다. API 주소는 `BIKE_API_BASE_URL`로 지정합니다.

```sh
python3 tool/run_app.py
```

### 백엔드 환경 변수

FastAPI와 대여소 갱신 프로세스는 실행 환경, `대여소/.env`, 프로젝트 루트 `.env` 순으로 설정을 읽습니다. 같은 키가 별도 이름으로 설정되어 있으면 각 입력을 유지하고, 비어 있는 이름만 아래 호환 이름으로 채웁니다.

| API | 환경 변수 | 호환 이름 |
| --- | --- | --- |
| 서울 열린데이터광장 | `SEOUL_API_KEY` | `SEOUL_OPEN_API_KEY`, `SEOUL_BIKE_HISTORY_API_KEY` |
| 기상청 API 허브 | `KMA_API_KEY` | `KMA_SERVICE_KEY` |

서울 키는 사용하려는 서비스(`bikeList`, `bikeListHist` 등)의 조회 권한을 갖고 있어야 합니다. 기상청 키도 사용하는 예보 및 관측 API에 접근할 수 있어야 합니다.
