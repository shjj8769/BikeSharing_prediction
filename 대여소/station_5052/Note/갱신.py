"""5052의 수량 수집과 예측을 한 번 또는 매시간 실행합니다."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from station_5052.update import main

if __name__ == "__main__":
    main()
