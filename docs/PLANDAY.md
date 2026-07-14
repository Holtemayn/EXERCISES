# Planday staffing integration

CafeCaster reads assigned shifts from Planday and joins them to cleaned sales and the latest daypart forecast. Raw Planday records are stored separately from POS data.

## Required scopes

The Planday application needs:

- `shift:read` for scheduled shifts;
- `timeandcost:read` for break-adjusted duration and planned labor cost.

The customer refresh token is exchanged at `https://id.planday.com/connect/token`. API calls send both `Authorization: Bearer …` and `X-ClientId`. Secrets belong in local `.env` or Railway environment variables, never in source control.

## Sync

```bash
cafecaster sync-planday --from 2023-01-01 --to 2026-08-10
cafecaster planday-audit
```

The sync is idempotent and refreshes one calendar month at a time. It filters by the configured department and employee group. Open/unassigned shifts are retained for audit but do not count as staffed hours.

In Railway, the first successful Planday run backfills month by month from the
first POS sale through 28 days ahead. The `planday` sync marker is written only
after the complete historical range succeeds. Later nightly runs refresh the
rolling period from 28 days back through 28 days ahead, so changed shifts and
TimeAndCost corrections are picked up without repeating the full backfill.

## Allocation and metrics

Each assigned shift is intersected with the reporting blocks:

- morning: 09:00–10:59;
- lunch: 11:00–13:29;
- afternoon: 13:30–17:59;
- evening: 18:00–21:59.

Planday TimeAndCost duration excludes unpaid break time. CafeCaster scales each shift's block overlaps to this authoritative duration. Since the endpoint does not expose the exact clock time of each break, the break adjustment is distributed proportionally across the shift.

The active `staffing_rules` row defaults to 600 DKK revenue per planned staff hour. Below 600 is classified as `labor_share_high`; above 600 is `labor_share_low`, which may indicate understaffing. Planned labor cost divided by revenue is also exposed as the actual percentage when TimeAndCost is available.

The operational XGBoost daypart model predicts the share of daily revenue in
each block and reconciles the four blocks to the daily XGBoost forecast.
`staffing_daypart_rules` adds block duration and minimum average coverage:

- morning: 2.0 hours and minimum 2 employees;
- lunch: 2.5 hours and minimum 3 employees;
- afternoon: 4.5 hours and minimum 2 employees;
- evening: 4.0 hours and minimum 2 employees.

Desired hours are the greater of `forecast revenue / 600` and `duration ×
minimum average headcount`. `planned_minus_desired_staff_hours` is positive for
surplus planned capacity and negative for a likely staffing shortage.

The main analytical views are:

- `planday_shift_dayparts`;
- `staffing_sales_dayparts`;
- `staffing_sales_daily`.

The `/staffing` dashboard uses actual cleaned revenue for historical dates and automatically uses the latest daypart forecast when future predictions are available.
