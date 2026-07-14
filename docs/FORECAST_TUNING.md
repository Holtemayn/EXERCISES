# XGBoost and TFT tuning study

## Decision

Use the tuned XGBoost configuration as the production candidate. Keep TFT as a
challenger experiment until it passes a new, untouched forward holdout. Do not
blend the current models: their latest-holdout errors are strongly correlated,
and an untuned 50/50 blend is worse than XGBoost alone.

## Evaluation contract

- Daily cleaned demand target, with registered business events isolated.
- Direct 16-day forecast horizon and rolling 730-day training window.
- Parameter selection never uses the newest 84 days.
- The newest 84 days are evaluated once after each model is selected.
- Historical observed weather is an oracle, not archived as-of forecast weather.
- TFT needs a regular daily grid. Excluded training dates are filled with a
  neutral weekday median solely inside the training window and are never scored.

## XGBoost

The search evaluated 40 configurations on the same 10 randomly sampled,
time-ordered pre-holdout origins. It varied objective, learning rate, tree count,
depth, child weight, row/column sampling and L1/L2 regularization.

Selected parameters:

```json
{
  "objective": "reg:squarederror",
  "learning_rate": 0.01,
  "n_estimators": 1800,
  "max_depth": 4,
  "min_child_weight": 10.0,
  "subsample": 0.8,
  "colsample_bytree": 0.65,
  "reg_alpha": 5.0,
  "reg_lambda": 100.0
}
```

| Evaluation | Reference | Tuned | Change |
| --- | ---: | ---: | ---: |
| Pre-holdout MAE | 5,466 DKK | 5,227 DKK | -239 DKK (-4.4%) |
| Latest 84-day MAE | 8,752 DKK | 8,724 DKK | -28 DKK (-0.3%) |
| Latest WAPE | 17.9% | 17.8% | -0.1 pp |

The tuned model is more regularized and slower than the reference. Its latest
improvement is small, so deploy it with the reference parameters available as a
rollback/champion comparison.

## Temporal Fusion Transformer

Stage one screened 12 architectures for 150 gradient steps on three pre-holdout
origins. The four best advanced to 500 steps on eight different pre-holdout
origins. The stage-two winner was then evaluated once on the latest holdout.

Selected parameters:

```json
{
  "input_size": 168,
  "hidden_size": 16,
  "attention_head_size": 2,
  "hidden_continuous_size": 16,
  "dropout": 0.2,
  "learning_rate": 0.002,
  "max_steps": 500,
  "random_seed": 2026
}
```

| Evaluation | MAE | WAPE | Bias |
| --- | ---: | ---: | ---: |
| Stage-two pre-holdout | 4,536 DKK | 18.5% | -6.3% |
| Latest 84-day holdout | 10,025 DKK | 20.5% | +0.3% |

TFT's aggregate bias corrects on the newest period, but its daily errors become
larger. This is a regime-generalization failure, not just a level error. It must
not replace XGBoost based on the current evidence.

## Ensemble diagnostic

A fixed 50/50 mean of the already selected XGBoost and TFT predictions has MAE
8,923 DKK on the latest holdout. Their signed errors correlate at 0.796, so the
current TFT does not provide enough complementary error reduction to justify an
ensemble. This diagnostic did not participate in model selection.

## Next production gate

1. Implement tuned XGBoost as champion candidate with the old parameters kept as
   a rollback.
2. Evaluate using archived as-of weather forecasts; the weather oracle is
   optimistic.
3. Keep TFT as a challenger and score it forward on newly arriving days without
   changing its parameters.
4. Revisit TFT only after a new untouched holdout exists, preferably with
   recency weighting, quantile loss and regime calibration developed strictly on
   pre-holdout data.

Raw artifacts: `artifacts/forecasting/xgb-large-tuning.json` and
`artifacts/forecasting/tft-large-tuning.json`.
