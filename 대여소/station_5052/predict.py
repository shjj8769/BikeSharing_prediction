import argparse

import holidays
import joblib
import numpy as np
import pandas as pd
from threadpoolctl import threadpool_limits

from .data import MODEL_FILE, PREDICTION_FILE, STATION, local_time, read_counts, write_csv
from .weather import get_weather

MODEL_NAME = "2023→2026 1차 잔차 보정"
RAIN_CUTS = (0.2, 0.5, 1.8)
POLICY_COLUMNS = (
    "기후동행카드_도입", "도로공사_및_대여소_폐쇄", "원그로브_준공", "코엑스_마곡_개관",
)


def reference_features(origin, count, weather, bundle):
    if origin.year != 2026:
        raise ValueError("2026년 외 기준 시각에는 인구·세대수 및 정책 입력이 필요합니다.")
    rain = weather["시간강수량(mm)"]
    rain_level = int(np.searchsorted(RAIN_CUTS, rain, side="left")) + 1 if rain > 0 else 0
    holiday = origin.date() in holidays.KR(years=origin.year)
    weekend = origin.dayofweek >= 5
    month = 2 * np.pi * (origin.month - 1) / 12
    hour = 2 * np.pi * origin.hour / 24
    values = {
        **weather, bundle["target_column"]: count,
        "평일": int(not (weekend or holiday)), "주말": int(weekend), "법정공휴일": int(holiday),
        "연도": origin.year, "월_sin": np.sin(month), "월_cos": np.cos(month),
        "시간대_sin": np.sin(hour), "시간대_cos": np.cos(hour),
        **dict.fromkeys(POLICY_COLUMNS, 1),
        "인구수_정규화": (63000 - 54000) / (61000 - 54000),
        "세대수_정규화": (30000 - 26000) / (29000 - 26000),
        "강수X": int(rain_level == 0),
        **{f"{level}단계강수": int(rain_level == level) for level in range(1, 5)},
    }
    needed = bundle["trip_count_input_columns"]
    if set(values) != set(needed) or not np.isfinite(list(values.values())).all():
        raise ValueError(f"5052 모델 입력 오류. 누락 컬럼: {sorted(set(needed) - set(values))}")
    row = pd.DataFrame([values], columns=needed)
    for column, model in bundle["trip_count_models"].items():
        row[column] = model.predict(row[needed])
    row = row[bundle["observation_columns"]]
    if not np.isfinite(row.to_numpy()).all():
        raise ValueError("5052 대여·반납 예측 입력에 결측값이 있습니다.")
    return row.iloc[0].to_dict()


def forecast(bundle, origin, count, weather):
    if bundle["schema_version"] != 1 or bundle["station_id"] != STATION or bundle["forecast_hours"] != 48:
        raise ValueError("5052의 48시간 예측 모델 형식이 아닙니다.")
    result = []
    previous = count
    with threadpool_limits(limits=2):
        reference = reference_features(origin, count, weather, bundle)
        model_inputs = {f"기준_{column}": value for column, value in reference.items()
                        if column != bundle["target_column"]}
        for hours in range(1, bundle["forecast_hours"] + 1):
            target = origin + pd.Timedelta(hours=hours)
            group = "주말" if target.dayofweek >= 5 else "평일"
            angles = (
                2 * np.pi * (target.month - 1) / 12,
                2 * np.pi * target.hour / 24,
                2 * np.pi * target.dayofweek / 7,
            )
            values = {"직전_대여가능수량": previous, **model_inputs}
            for name, angle in zip(("월", "시간", "요일"), angles):
                values.update({f"대상_{name}_sin": np.sin(angle), f"대상_{name}_cos": np.cos(angle)})
            columns = bundle["forecast_input_columns"]
            if set(values) != set(columns):
                raise ValueError("5052 보팅 모델의 입력 컬럼이 일치하지 않습니다.")
            row = pd.DataFrame([values], columns=columns)
            model_key = (group, hours)
            base = max(0.0, float(bundle["base_models"][model_key].predict(row)[0]))
            residual_input = row.assign(**{"직전 단계 예측값": base})
            if residual_input.columns.tolist() != bundle["residual_input_columns"]:
                raise ValueError("5052 잔차 모델의 입력 컬럼이 일치하지 않습니다.")
            correction = float(bundle["residual_models"][model_key].predict(residual_input)[0])
            prediction = max(0.0, base + correction)
            result.append({
                "기준시각": str(origin), "시각": str(target), "몇시간뒤": hours, "종류": group,
                "모델": MODEL_NAME, "예측대수": round(prediction), "보정예측값": prediction,
            })
            previous = base
    return pd.DataFrame(result)


def run(origin=None, *, output=PREDICTION_FILE):
    observations = read_counts()
    if observations.empty:
        raise ValueError("5052 대여소의 수량 기록이 없습니다.")
    origin = local_time(origin) if origin is not None else observations["시각"].max()
    match = observations.loc[observations["시각"].eq(origin), "대여가능수량"]
    if match.empty or origin != origin.floor("h"):
        raise ValueError(f"{origin} 정시 실제 대여가능수량이 없습니다.")
    count = float(match.iloc[-1])
    if not np.isfinite(count) or count < 0:
        raise ValueError(f"{origin} 실제 대여가능수량이 유효하지 않습니다.")
    weather = get_weather(origin)
    result = forecast(joblib.load(MODEL_FILE), origin, count, weather)
    write_csv(result, output)
    return result


def main():
    parser = argparse.ArgumentParser(description="5052 대여소 48시간 예측")
    parser.add_argument("origin", nargs="?", help="예측 기준 시각 (한국시간)")
    args = parser.parse_args()
    result = run(args.origin)
    print(f"5052 예측 {len(result)}시간 저장: {PREDICTION_FILE}", flush=True)
