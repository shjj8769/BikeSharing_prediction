"""5052의 기준 시각 실제 수량과 기상청 관측으로 48시간을 예측합니다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from station_5052.predict import main

if __name__ == "__main__":
    main()
