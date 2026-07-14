from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import numpy as np

from cafecaster.config import EnrichmentSettings
from cafecaster.forecasting import XGBDemandModel, load_daily_demand, random_origin_folds
from cafecaster.storage import Warehouse


settings = EnrichmentSettings.from_env()
with Warehouse(settings.db_path) as warehouse:
    rows = load_daily_demand(warehouse.connection)

folds = random_origin_folds(
    rows, count=12, horizon_days=16, min_train_days=365,
    exclude_latest_days=84, seed=2026,
)
fitted = []
gain_by_feature: dict[str, list[float]] = {}
for fold in folds:
    start = fold.origin - timedelta(days=730)
    train = tuple(row for row in fold.train if row.demand_date >= start)
    model = XGBDemandModel(
        4, weather=True, prediction_length=16, objective="reg:squarederror",
        learning_rate=0.03, n_estimators=300, max_depth=3,
    )
    model.fit(train, fold.origin)
    origins = tuple(fold.origin for _ in fold.test)
    x = model.features.transform(fold.test, origins)
    y = np.asarray([row.net_sales for row in fold.test], dtype=float)
    prediction = np.maximum(0.0, model.model.predict(x))
    names = model.features.feature_names()
    score = model.model.get_booster().get_score(importance_type="gain")
    for index, name in enumerate(names):
        gain_by_feature.setdefault(name, []).append(float(score.get(f"f{index}", 0.0)))
    fitted.append((model, x, y, prediction))

actual = np.concatenate([item[2] for item in fitted])
baseline_prediction = np.concatenate([item[3] for item in fitted])
baseline_mae = float(np.mean(np.abs(baseline_prediction - actual)))
rng = np.random.default_rng(2026)
importance = []
for column, name in enumerate(names):
    repeat_mae = []
    for _ in range(30):
        predictions = []
        for model, x, _, _ in fitted:
            permuted = x.copy()
            permuted[:, column] = rng.permutation(permuted[:, column])
            predictions.append(np.maximum(0.0, model.model.predict(permuted)))
        repeat_mae.append(float(np.mean(np.abs(np.concatenate(predictions) - actual))))
    deltas = np.asarray(repeat_mae) - baseline_mae
    gains = np.asarray(gain_by_feature[name])
    importance.append({
        "feature": name,
        "permutation_mae_delta_mean": float(deltas.mean()),
        "permutation_mae_delta_p10": float(np.quantile(deltas, 0.1)),
        "permutation_mae_delta_p90": float(np.quantile(deltas, 0.9)),
        "gain_mean": float(gains.mean()),
        "folds_with_gain": int(np.count_nonzero(gains)),
    })

output = {
    "method": "12 random time-ordered origins; 730-day training; 30 within-fold permutations",
    "weather_source": "observed_oracle",
    "baseline_mae": baseline_mae,
    "observations": int(len(actual)),
    "features": sorted(importance, key=lambda row: row["permutation_mae_delta_mean"], reverse=True),
}
path = Path("artifacts/forecasting/feature-permutation-importance.json")
path.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(output, ensure_ascii=False, indent=2))
