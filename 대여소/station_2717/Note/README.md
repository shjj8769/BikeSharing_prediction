# 2717 운영 코드

현재 실행 경로와 데이터 도착 처리, 실행 명령은 상위 `README.md`를 참고하세요.

`features.py`는 원래 BikeProject의 `Note/bikes_final_system/direct48.py`에서 사용하는 43개 입력 계산식을 분리한 구현입니다. 원래 원점에서 48행 모두 계산 결과가 일치하는지 확인했습니다. 운영에서는 실제 최초 수집시각까지 확인하므로 늦게 도착한 완료 이력은 더 늦은 원점부터 반영됩니다.

`모델저장소.py`, `예측_만들기.py`는 App_Data_2717의 기존 추론 코드를 가져왔습니다. 예측 CLI는 `대여소` 폴더에서 `python3 -m station_2717.Note.예측_만들기`로 실행합니다. 기본 입력은 `Data/2717/model_inputs_48h.csv`의 과거 스냅샷입니다. 운영 입력은 `Data/2717/live/model_inputs_48h.csv`이며 운영 자동 갱신은 `갱신.py`를 사용합니다.
