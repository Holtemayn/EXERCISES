# Calendar and weather feature contract

## Sources

- Danish public holidays, marked days, and common days off: ErDerFerie.dk API.
- Historical weather: Open-Meteo Historical Weather API.
- Forecast weather: Open-Meteo Weather Forecast API.
- Location: 55.6761, 12.5683 in `Europe/Copenhagen`.

Every stored record carries its source and ingestion time. Forecast runs are appended rather than overwritten, which allows later forecast-accuracy and lead-time analysis.

## Weather variables

Hourly observations contain temperature, apparent temperature, humidity, precipitation, rain, showers, snow, WMO weather code and normalized weather type, thunder, total/low/mid/high cloud cover, sunshine duration, solar radiation, wind speed, wind direction, and gusts. Forecast rows also contain precipitation probability.

Only hours 08 through 21 are retained. This is interpreted as the half-open local interval `[08:00, 22:00)`.

## Model grains

The daily feature view aggregates all 14 retained weather hours. The daypart view maps hourly weather as follows:

| Forecast bracket | Weather hours | Sales target interval |
|---|---:|---:|
| morning | 08–10 | 09:00–10:59 |
| lunch | 11–13 | 11:00–13:29 |
| afternoon | 14–17 | 13:30–17:59 |
| evening | 18–21 | 18:00–close |

Hour 08 is intentional pre-opening context. Because weather is hourly, the 13:30 sales boundary cannot be represented exactly in the weather source; hour 13 is assigned to lunch and hour 14 onward to afternoon.

The future sales system should train one daily model and one daypart model. Agreement can later be measured by comparing the daily prediction with the sum of the four daypart predictions. The two models should use the corresponding `features_forecast_daily` and `features_forecast_dayparts` views from the same latest weather run.

Daily predictions belong in `demand_forecast_daily`, while the four component predictions belong in `demand_forecast_dayparts`. Both use the same `forecast_batch_id`. `demand_forecast_reconciliation` then exposes the absolute and relative discrepancy and an `agree_within_10_percent` flag. The raw discrepancy remains available if the operational agreement threshold changes later.

## Scheduling

Run `cafecaster sync-enrichment` daily after the sales sync. Historical writes are idempotent; each weather forecast invocation creates a timestamped run. Calendar sync defaults from the first sales year through two years beyond the current year.

## Baseline cleaning and event isolation

The raw POS tables are never edited. `training_line_disposition` applies the active `training_rules` record and retains a reason for every excluded line. The default rule set:

1. keeps `[08:00, 22:00)` local time;
2. removes checks above 5,000 DKK;
3. mutually matches equal and opposite product lines no more than 30 minutes apart and removes both sides;
4. removes every product whose name contains `staff` (case-insensitive) as a personnel product;
5. removes remaining unmatched negative lines;
6. removes cleaned days below 5,000 DKK; and
7. keeps public holidays and observances as known-ahead calendar features, while
   isolating explicitly registered business events from baseline training.

The 5,000 DKK day threshold sits just below the fifth percentile in the current historical data. It is stored as data—not embedded in model code—so it can be revised without rewriting the feature pipeline.

For exact reconciliation, the clean model's morning sales bracket includes valid opening-hour sales from 08:00–10:59. The reporting dashboard retains the user-facing 09:00–10:59 definition and shows earlier sales as “Øvrig tid”.

`business_events` contains venue-specific events such as big-screen football screenings. `events_daily` combines these with API calendar events. `features_training_event_days` preserves their cleaned outcomes for a future event model, while `/events` provides a dedicated exploratory report.
