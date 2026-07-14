# CafeCaster product and dashboard plan

## Product objective

Turn OnlinePOS history into a daily decision tool for purchasing, preparation, staffing, and product planning. The dashboard should answer a decision, not merely display everything available in the API.

## Priorities

### P0 — Trust the numbers

1. Preserve raw OnlinePOS values and build a documented analytics layer on top.
2. Treat `price` as the net line total. Do not multiply it by `amount`.
3. Normalize presentation labels without rewriting source history.
4. Surface returns, discounts, zero-value modifiers, current-catalog coverage, freshness, and sync gaps.
5. Add repeatable tests for every business metric.

Exit criterion: a daily revenue total can be reconciled against OnlinePOS for sampled days, and dashboard code contains no independent metric formulas.

### P1 — Decision dashboard MVP

Build a responsive, read-only dashboard with four views:

| View | Decision | Show | User can manipulate |
|---|---|---|---|
| Overview | How is the café performing? | Net sales, transactions, average ticket, units, discounts/returns, trend and comparison | Date range; previous period or prior year |
| Demand rhythm | When should we prepare and staff? | Weekday × hour heatmap, hourly sales and transactions | Weekday, hour range, product group |
| Product mix | What should we stock and promote? | Group contribution, product rank, units and revenue, change versus baseline | Group, product, metric, comparison period |
| Data health | Can today’s numbers be trusted? | Latest sale, sync coverage, failures, returns, zero-value lines, unmapped historical products | Date range and severity |

Do not feature `pax`, `department`, or `clerk` in the MVP: the current data contains no useful variation in those fields. Payment type should be secondary until nonstandard values are mapped.

Exit criterion: the owner can answer the four decisions above in under two minutes on desktop and phone.

### P2 — Forecast MVP

1. Establish simple baselines first: same weekday, rolling median, and prior-year weekday.
2. Backtest forecasts by product group and high-volume products.
3. Add weather, holidays, and manually tagged events only when they improve backtests.
4. Show prediction intervals and recent forecast error, not only a single number.

Exit criterion: the chosen model beats the seasonal baseline on held-out weeks for the operational segments it recommends.

### P3 — Planning and scenario controls

Keep source facts immutable. Store user assumptions separately with author and timestamp.

| Input | Purpose | Output |
|---|---|---|
| Forecast date/horizon | Select planning window | Expected demand with range |
| Weather/event override | Test a scenario | Forecast delta versus baseline |
| Waste/safety factor | Set operational tolerance | Suggested prep quantity |
| Manual override + note | Apply local knowledge | Final plan with audit trail |

Exit criterion: each recommendation shows the forecast, assumptions, override, and final quantity separately.

### P4 — Operational automation

Schedule ingestion, dashboard refresh, anomaly alerts, and a daily prep summary only after the first three stages are trusted.

## Platform decision

Use Observable Framework for the first dashboard. It fits the existing DuckDB/Python project, produces responsive code-owned dashboards, supports data loaders and client-side DuckDB, and can be iterated naturally with AI coding tools.

Keep the analytics layer UI-independent so another renderer remains possible:

- Looker Studio is useful when Google-native sharing and drag-and-drop report editing matter most. Its automation surface is strongest for connectors, template instantiation, assets, and permissions; report layout still requires template/manual authoring. A local DuckDB file also needs to be published through a supported cloud source or custom connector.
- Streamlit is the fastest Python-only prototype path, but offers less control over a polished responsive information design.
- Next.js/React is the later choice if CafeCaster becomes a multi-user operational application with authentication, writebacks, and rich scenario workflows.

## Build sequence

1. Analytics views and data audit (started).
2. Reconcile sampled daily totals with OnlinePOS.
3. Create the Observable dashboard shell and data loaders.
4. Implement Overview and Data health first.
5. Add Demand rhythm and Product mix after stakeholder review.
6. Backtest forecasting baselines before exposing recommendations.

## Known data findings (2026-07-13 snapshot)

- 672,321 sale lines and 262,531 checks from 2023-01-11 through 2026-07-12.
- Net sales are approximately DKK 30.97M using `SUM(price)`.
- 2,712 negative-quantity lines and 3,561 negative-price lines require return handling.
- 48,051 zero-value lines are often modifiers or bundled items and should not automatically be treated as errors.
- 94,983 historical sale lines reference products absent from the current 307-product catalog; history must retain the sale-time product labels.
- `pax` is always zero, `department` is always `Kasse`, and `clerk` is always `0`.
- Three failed sync attempts were recorded for 2024-05-28 through 2024-05-30; all three dates also have later successful completion checkpoints, so they are historical incidents rather than current gaps.
- All expected dates have completion checkpoints. Two checkpoints need reconciliation: 2023-05-02 reports 424 received versus 420 stored lines, and 2023-06-23 reports 753 versus 752.
