from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Iterable

import duckdb


def parse_decimal(value: Any) -> Decimal | None:
    if value in (None, ""):
        return None
    text = str(value).strip().replace(".", "").replace(",", ".")
    return Decimal(text)


class Warehouse:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = duckdb.connect(str(path))
        self._create_schema()

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "Warehouse":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _create_schema(self) -> None:
        self.connection.execute("""
            CREATE TABLE IF NOT EXISTS products (
                product_id BIGINT PRIMARY KEY,
                name VARCHAR,
                group_id BIGINT,
                group_name VARCHAR,
                price_1 DECIMAL(18, 2),
                price_2 DECIMAL(18, 2),
                price_3 DECIMAL(18, 2),
                price_4 DECIMAL(18, 2),
                price_5 DECIMAL(18, 2),
                standard_price DECIMAL(18, 2),
                cost_price DECIMAL(18, 2),
                ean_1 VARCHAR,
                ean_2 VARCHAR,
                description VARCHAR,
                raw_json JSON,
                synced_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS sales (
                sale_line_id BIGINT PRIMARY KEY,
                check_number BIGINT,
                sold_at TIMESTAMPTZ,
                product_id BIGINT,
                product_name VARCHAR,
                product_group_id BIGINT,
                product_group VARCHAR,
                amount DECIMAL(18, 3),
                price DECIMAL(18, 2),
                discount DECIMAL(18, 2),
                payment_type VARCHAR,
                clerk VARCHAR,
                pax INTEGER,
                department VARCHAR,
                ean_1 VARCHAR,
                ean_2 VARCHAR,
                ean_3 VARCHAR,
                ean_4 VARCHAR,
                raw_json JSON,
                synced_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS sync_state (
                stream VARCHAR PRIMARY KEY,
                synced_through TIMESTAMPTZ,
                updated_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS sync_days (
                stream VARCHAR,
                day DATE,
                row_count BIGINT,
                completed_at TIMESTAMPTZ,
                PRIMARY KEY (stream, day)
            );
            CREATE TABLE IF NOT EXISTS sync_failures (
                stream VARCHAR,
                day DATE,
                error VARCHAR,
                failed_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS calendar_events (
                event_date DATE,
                slug VARCHAR,
                name VARCHAR,
                category VARCHAR,
                is_public_holiday BOOLEAN,
                is_observance BOOLEAN,
                is_day_off BOOLEAN,
                is_school_holiday BOOLEAN,
                source_url VARCHAR,
                raw_json JSON,
                synced_at TIMESTAMPTZ,
                PRIMARY KEY (event_date, slug)
            );
            CREATE TABLE IF NOT EXISTS business_events (
                event_date DATE,
                slug VARCHAR,
                name VARCHAR,
                event_type VARCHAR,
                exclude_from_baseline BOOLEAN,
                source_url VARCHAR,
                notes VARCHAR,
                created_at TIMESTAMPTZ,
                PRIMARY KEY (event_date, slug)
            );
            CREATE TABLE IF NOT EXISTS training_rules (
                rule_set_id VARCHAR PRIMARY KEY,
                opening_start_hour INTEGER,
                opening_end_hour INTEGER,
                max_check_net_sales DOUBLE,
                min_daily_net_sales DOUBLE,
                reversal_window_minutes INTEGER,
                reversal_amount_tolerance DOUBLE,
                is_active BOOLEAN,
                updated_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS weather_observed_hourly (
                weather_date DATE,
                weather_hour INTEGER,
                temperature_2m DOUBLE,
                apparent_temperature DOUBLE,
                relative_humidity_2m DOUBLE,
                precipitation DOUBLE,
                rain DOUBLE,
                showers DOUBLE,
                snowfall DOUBLE,
                precipitation_probability DOUBLE,
                weather_code INTEGER,
                weather_type VARCHAR,
                is_thunder BOOLEAN,
                cloud_cover DOUBLE,
                cloud_cover_low DOUBLE,
                cloud_cover_mid DOUBLE,
                cloud_cover_high DOUBLE,
                sunshine_duration DOUBLE,
                shortwave_radiation DOUBLE,
                wind_speed_10m DOUBLE,
                wind_direction_10m DOUBLE,
                wind_gusts_10m DOUBLE,
                source VARCHAR,
                synced_at TIMESTAMPTZ,
                PRIMARY KEY (weather_date, weather_hour)
            );
            CREATE TABLE IF NOT EXISTS weather_forecast_hourly (
                forecast_run_at TIMESTAMPTZ,
                weather_date DATE,
                weather_hour INTEGER,
                temperature_2m DOUBLE,
                apparent_temperature DOUBLE,
                relative_humidity_2m DOUBLE,
                precipitation DOUBLE,
                rain DOUBLE,
                showers DOUBLE,
                snowfall DOUBLE,
                precipitation_probability DOUBLE,
                weather_code INTEGER,
                weather_type VARCHAR,
                is_thunder BOOLEAN,
                cloud_cover DOUBLE,
                cloud_cover_low DOUBLE,
                cloud_cover_mid DOUBLE,
                cloud_cover_high DOUBLE,
                sunshine_duration DOUBLE,
                shortwave_radiation DOUBLE,
                wind_speed_10m DOUBLE,
                wind_direction_10m DOUBLE,
                wind_gusts_10m DOUBLE,
                source VARCHAR,
                PRIMARY KEY (forecast_run_at, weather_date, weather_hour)
            );
            CREATE TABLE IF NOT EXISTS demand_forecast_daily (
                forecast_batch_id VARCHAR,
                target_date DATE,
                predicted_net_sales DOUBLE,
                prediction_lower DOUBLE,
                prediction_upper DOUBLE,
                model_version VARCHAR,
                created_at TIMESTAMPTZ,
                PRIMARY KEY (forecast_batch_id, target_date)
            );
            ALTER TABLE demand_forecast_daily
                ADD COLUMN IF NOT EXISTS forecast_horizon INTEGER;
            ALTER TABLE demand_forecast_daily
                ADD COLUMN IF NOT EXISTS explanation JSON;
            CREATE TABLE IF NOT EXISTS demand_forecast_dayparts (
                forecast_batch_id VARCHAR,
                target_date DATE,
                daypart VARCHAR,
                predicted_net_sales DOUBLE,
                prediction_lower DOUBLE,
                prediction_upper DOUBLE,
                model_version VARCHAR,
                created_at TIMESTAMPTZ,
                PRIMARY KEY (forecast_batch_id, target_date, daypart)
            );
            CREATE TABLE IF NOT EXISTS staffing_rules (
                rule_set_id VARCHAR PRIMARY KEY,
                revenue_per_staff_hour_target DOUBLE,
                is_active BOOLEAN,
                updated_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS staffing_daypart_rules (
                daypart VARCHAR PRIMARY KEY,
                duration_hours DOUBLE,
                minimum_average_headcount DOUBLE,
                is_active BOOLEAN,
                updated_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS pipeline_runs (
                run_id VARCHAR PRIMARY KEY,
                job_type VARCHAR,
                started_at TIMESTAMPTZ,
                completed_at TIMESTAMPTZ,
                status VARCHAR,
                model_version VARCHAR,
                details JSON,
                error VARCHAR
            );
            CREATE TABLE IF NOT EXISTS planday_shifts (
                shift_id BIGINT PRIMARY KEY,
                department_id BIGINT,
                employee_id BIGINT,
                employee_group_id BIGINT,
                position_id BIGINT,
                shift_type_id BIGINT,
                punch_clock_shift_id BIGINT,
                shift_status VARCHAR,
                shift_date DATE,
                start_at_local TIMESTAMP,
                end_at_local TIMESTAMP,
                modified_at TIMESTAMPTZ,
                raw_json JSON,
                synced_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS planday_shift_costs (
                shift_id BIGINT PRIMARY KEY,
                duration_hours DOUBLE,
                labor_cost DOUBLE,
                employee_id BIGINT,
                shift_date DATE,
                shift_type_id BIGINT,
                position_id BIGINT,
                raw_json JSON,
                synced_at TIMESTAMPTZ
            );

            INSERT OR IGNORE INTO training_rules VALUES
                ('default', 8, 22, 5000, 5000, 30, 0.01, TRUE, CURRENT_TIMESTAMP);
            INSERT OR IGNORE INTO staffing_rules VALUES
                ('default', 600, TRUE, CURRENT_TIMESTAMP);
            INSERT OR IGNORE INTO staffing_daypart_rules VALUES
                ('morning', 2.0, 2.0, TRUE, CURRENT_TIMESTAMP),
                ('lunch', 2.5, 3.0, TRUE, CURRENT_TIMESTAMP),
                ('afternoon', 4.5, 2.0, TRUE, CURRENT_TIMESTAMP),
                ('evening', 4.0, 2.0, TRUE, CURRENT_TIMESTAMP);

            INSERT OR IGNORE INTO business_events VALUES
                ('2023-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2024-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2025-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2026-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2027-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2028-06-23', 'sankt-hans', 'Sankt Hans', 'cultural_event', TRUE, NULL, 'Årlig mærkedag', CURRENT_TIMESTAMP),
                ('2024-06-16', 'euro-2024-slovenia-denmark', 'EM: Slovenien–Danmark', 'football_screening', TRUE, 'https://www.uefa.com/uefaeuro/history/news/0268-121cae215b9e-1c253b7ae3f6-1000--denmark-all-their-euro-records-and-stats/', 'Storskærm', CURRENT_TIMESTAMP),
                ('2024-06-20', 'euro-2024-denmark-england', 'EM: Danmark–England', 'football_screening', TRUE, 'https://www.uefa.com/uefaeuro/history/news/0268-121cae215b9e-1c253b7ae3f6-1000--denmark-all-their-euro-records-and-stats/', 'Storskærm', CURRENT_TIMESTAMP),
                ('2024-06-25', 'euro-2024-denmark-serbia', 'EM: Danmark–Serbien', 'football_screening', TRUE, 'https://www.uefa.com/uefaeuro/history/news/0268-121cae215b9e-1c253b7ae3f6-1000--denmark-all-their-euro-records-and-stats/', 'Storskærm', CURRENT_TIMESTAMP),
                ('2024-06-29', 'euro-2024-germany-denmark', 'EM: Tyskland–Danmark', 'football_screening', TRUE, 'https://www.uefa.com/uefaeuro/history/news/0268-121cae215b9e-1c253b7ae3f6-1000--denmark-all-their-euro-records-and-stats/', 'Storskærm', CURRENT_TIMESTAMP);

            CREATE OR REPLACE VIEW analytics_sales AS
            SELECT
                s.sale_line_id,
                s.check_number,
                s.sold_at,
                CAST(s.sold_at AT TIME ZONE 'Europe/Copenhagen' AS TIMESTAMP) AS sold_at_local,
                CAST(s.sold_at AT TIME ZONE 'Europe/Copenhagen' AS DATE) AS sale_date,
                EXTRACT('hour' FROM s.sold_at AT TIME ZONE 'Europe/Copenhagen')::INTEGER AS sale_hour,
                EXTRACT('minute' FROM s.sold_at AT TIME ZONE 'Europe/Copenhagen')::INTEGER AS sale_minute,
                (
                    EXTRACT('hour' FROM s.sold_at AT TIME ZONE 'Europe/Copenhagen') * 60
                    + EXTRACT('minute' FROM s.sold_at AT TIME ZONE 'Europe/Copenhagen')
                )::INTEGER AS minute_of_day,
                CASE
                    WHEN minute_of_day BETWEEN 540 AND 659 THEN 'morning'
                    WHEN minute_of_day BETWEEN 660 AND 809 THEN 'lunch'
                    WHEN minute_of_day BETWEEN 810 AND 1079 THEN 'afternoon'
                    WHEN minute_of_day >= 1080 THEN 'evening'
                    ELSE 'other'
                END AS sales_daypart,
                EXTRACT('isodow' FROM s.sold_at AT TIME ZONE 'Europe/Copenhagen')::INTEGER AS weekday_number,
                s.product_id,
                TRIM(s.product_name) AS product_name,
                s.product_group_id,
                TRIM(REGEXP_REPLACE(s.product_group, '\\s+', ' ', 'g')) AS product_group,
                s.amount AS units,
                s.price AS net_sales,
                s.price + s.discount AS gross_sales,
                s.discount,
                s.payment_type,
                s.price < 0 OR s.amount < 0 AS is_return,
                s.price = 0 AS is_zero_value,
                p.product_id IS NOT NULL AS in_current_catalog
            FROM sales AS s
            LEFT JOIN products AS p USING (product_id);

            CREATE OR REPLACE VIEW analytics_daily AS
            SELECT
                sale_date,
                SUM(net_sales) AS net_sales,
                SUM(gross_sales) AS gross_sales,
                SUM(discount) AS discounts,
                SUM(units) AS units,
                COUNT(DISTINCT check_number) AS transactions,
                SUM(net_sales) / NULLIF(COUNT(DISTINCT check_number), 0) AS average_ticket,
                SUM(CASE WHEN is_return THEN net_sales ELSE 0 END) AS return_value,
                COUNT(*) FILTER (WHERE is_return) AS return_lines,
                COUNT(*) AS sale_lines
            FROM analytics_sales
            GROUP BY sale_date;

            CREATE OR REPLACE VIEW analytics_product_daily AS
            SELECT
                sale_date,
                product_id,
                product_name,
                product_group_id,
                product_group,
                SUM(net_sales) AS net_sales,
                SUM(gross_sales) AS gross_sales,
                SUM(discount) AS discounts,
                SUM(units) AS units,
                COUNT(DISTINCT check_number) AS transactions,
                COUNT(*) AS sale_lines,
                BOOL_OR(in_current_catalog) AS in_current_catalog
            FROM analytics_sales
            GROUP BY ALL;

            CREATE OR REPLACE VIEW analytics_data_health_daily AS
            WITH bounds AS (
                SELECT MIN(day) AS first_day, MAX(day) AS last_day
                FROM sync_days
                WHERE stream = 'sales'
            ),
            calendar AS (
                SELECT CAST(value AS DATE) AS day
                FROM bounds,
                GENERATE_SERIES(first_day, last_day, INTERVAL 1 DAY) AS dates(value)
            ),
            actual AS (
                SELECT sale_date AS day, COUNT(*) AS actual_sale_lines
                FROM analytics_sales
                GROUP BY sale_date
            ),
            failures AS (
                SELECT day, COUNT(*) AS failed_attempts, MAX(failed_at) AS last_failed_at
                FROM sync_failures
                WHERE stream = 'sales'
                GROUP BY day
            )
            SELECT
                calendar.day,
                sync_days.completed_at IS NOT NULL AS checkpoint_complete,
                sync_days.row_count AS checkpoint_sale_lines,
                COALESCE(actual.actual_sale_lines, 0) AS actual_sale_lines,
                COALESCE(failures.failed_attempts, 0) AS failed_attempts,
                failures.last_failed_at,
                sync_days.completed_at IS NOT NULL
                    AND sync_days.row_count != COALESCE(actual.actual_sale_lines, 0)
                    AS row_count_mismatch
            FROM calendar
            LEFT JOIN sync_days
                ON sync_days.stream = 'sales' AND sync_days.day = calendar.day
            LEFT JOIN actual ON actual.day = calendar.day
            LEFT JOIN failures ON failures.day = calendar.day;

            CREATE OR REPLACE VIEW calendar_daily AS
            SELECT
                event_date,
                BOOL_OR(is_public_holiday) AS is_public_holiday,
                BOOL_OR(is_observance) AS is_observance,
                BOOL_OR(is_day_off) AS is_day_off,
                BOOL_OR(is_school_holiday) AS is_school_holiday,
                COUNT(*) AS calendar_event_count,
                STRING_AGG(DISTINCT name, ' · ' ORDER BY name) AS calendar_event_names
            FROM calendar_events
            GROUP BY event_date;

            CREATE OR REPLACE VIEW events_daily AS
            WITH event_rows AS (
                SELECT
                    event_date,
                    name,
                    CASE WHEN is_public_holiday THEN 'public_holiday'
                         WHEN is_school_holiday THEN 'school_holiday'
                         WHEN is_day_off THEN 'day_off'
                         ELSE 'observance' END AS event_type,
                    TRUE AS exclude_from_baseline
                FROM calendar_events
                UNION ALL
                SELECT event_date, name, event_type, exclude_from_baseline
                FROM business_events
            )
            SELECT
                event_date,
                STRING_AGG(DISTINCT name, ' · ' ORDER BY name) AS event_names,
                STRING_AGG(DISTINCT event_type, ' · ' ORDER BY event_type) AS event_types,
                BOOL_OR(exclude_from_baseline) AS exclude_from_baseline,
                COUNT(*) AS event_count
            FROM event_rows
            GROUP BY event_date;

            CREATE OR REPLACE VIEW training_reversal_pairs AS
            WITH rules AS (
                SELECT * FROM training_rules WHERE is_active ORDER BY updated_at DESC LIMIT 1
            ),
            candidates AS (
                SELECT
                    negative.sale_line_id AS negative_sale_line_id,
                    positive.sale_line_id AS positive_sale_line_id,
                    ABS(EPOCH(positive.sold_at_local - negative.sold_at_local)) AS seconds_apart,
                    ROW_NUMBER() OVER (
                        PARTITION BY negative.sale_line_id
                        ORDER BY ABS(EPOCH(positive.sold_at_local - negative.sold_at_local)), positive.sale_line_id
                    ) AS negative_rank,
                    ROW_NUMBER() OVER (
                        PARTITION BY positive.sale_line_id
                        ORDER BY ABS(EPOCH(positive.sold_at_local - negative.sold_at_local)), negative.sale_line_id
                    ) AS positive_rank
                FROM analytics_sales AS negative
                JOIN analytics_sales AS positive
                    ON positive.sale_date = negative.sale_date
                    AND positive.product_id = negative.product_id
                    AND positive.net_sales > 0
                    AND negative.net_sales < 0
                CROSS JOIN rules
                WHERE ABS(positive.net_sales + negative.net_sales) <= rules.reversal_amount_tolerance
                  AND ABS(EPOCH(positive.sold_at_local - negative.sold_at_local))
                      <= rules.reversal_window_minutes * 60
            )
            SELECT negative_sale_line_id, positive_sale_line_id, seconds_apart
            FROM candidates
            WHERE negative_rank = 1 AND positive_rank = 1;

            CREATE OR REPLACE VIEW training_line_disposition AS
            WITH rules AS (
                SELECT * FROM training_rules WHERE is_active ORDER BY updated_at DESC LIMIT 1
            ),
            checks AS (
                SELECT sale_date, check_number, SUM(net_sales) AS check_net_sales
                FROM analytics_sales
                GROUP BY sale_date, check_number
            ),
            paired_lines AS (
                SELECT negative_sale_line_id AS sale_line_id FROM training_reversal_pairs
                UNION ALL
                SELECT positive_sale_line_id AS sale_line_id FROM training_reversal_pairs
            )
            SELECT
                a.*,
                checks.check_net_sales,
                a.sale_hour >= rules.opening_start_hour
                    AND a.sale_hour < rules.opening_end_hour AS is_within_opening_hours,
                checks.check_net_sales > rules.max_check_net_sales AS is_large_check,
                paired_lines.sale_line_id IS NOT NULL AS is_reversal_pair,
                LOWER(a.product_name) LIKE '%staff%' AS is_staff_product,
                a.net_sales < 0 AND paired_lines.sale_line_id IS NULL
                    AND NOT is_staff_product AS is_unmatched_negative,
                is_within_opening_hours
                    AND NOT is_large_check
                    AND NOT is_reversal_pair
                    AND NOT is_staff_product
                    AND NOT is_unmatched_negative AS is_transaction_eligible,
                CONCAT_WS(' · ',
                    CASE WHEN NOT is_within_opening_hours THEN 'outside_opening_hours' END,
                    CASE WHEN is_large_check THEN 'check_over_limit' END,
                    CASE WHEN is_reversal_pair THEN 'reversal_pair' END,
                    CASE WHEN is_staff_product THEN 'staff_product' END,
                    CASE WHEN is_unmatched_negative THEN 'unmatched_negative' END
                ) AS transaction_exclusion_reasons
            FROM analytics_sales AS a
            JOIN checks USING (sale_date, check_number)
            LEFT JOIN paired_lines USING (sale_line_id)
            CROSS JOIN rules;

            CREATE OR REPLACE VIEW training_clean_sales AS
            SELECT * EXCLUDE (
                check_net_sales, is_within_opening_hours, is_large_check,
                is_reversal_pair, is_staff_product, is_unmatched_negative,
                is_transaction_eligible, transaction_exclusion_reasons
            )
            FROM training_line_disposition
            WHERE is_transaction_eligible;

            CREATE OR REPLACE VIEW training_day_quality AS
            WITH rules AS (
                SELECT * FROM training_rules WHERE is_active ORDER BY updated_at DESC LIMIT 1
            ),
            raw_daily AS (
                SELECT sale_date, SUM(net_sales) AS raw_net_sales, COUNT(*) AS raw_sale_lines
                FROM analytics_sales GROUP BY sale_date
            ),
            clean_daily AS (
                SELECT sale_date, SUM(net_sales) AS cleaned_net_sales, COUNT(*) AS cleaned_sale_lines
                FROM training_clean_sales GROUP BY sale_date
            ),
            exclusions AS (
                SELECT
                    sale_date,
                    COUNT(*) FILTER (WHERE NOT is_within_opening_hours) AS outside_hours_lines,
                    COUNT(*) FILTER (WHERE is_large_check) AS large_check_lines,
                    COUNT(*) FILTER (WHERE is_reversal_pair) AS reversal_pair_lines,
                    COUNT(*) FILTER (WHERE is_staff_product) AS staff_product_lines,
                    COUNT(*) FILTER (WHERE is_unmatched_negative) AS unmatched_negative_lines
                FROM training_line_disposition GROUP BY sale_date
            )
            SELECT
                raw_daily.sale_date,
                raw_daily.raw_net_sales,
                COALESCE(clean_daily.cleaned_net_sales, 0) AS cleaned_net_sales,
                raw_daily.raw_sale_lines,
                COALESCE(clean_daily.cleaned_sale_lines, 0) AS cleaned_sale_lines,
                exclusions.outside_hours_lines,
                exclusions.large_check_lines,
                exclusions.reversal_pair_lines,
                exclusions.staff_product_lines,
                exclusions.unmatched_negative_lines,
                COALESCE(clean_daily.cleaned_net_sales, 0) <= 0 AS is_zero_day,
                COALESCE(clean_daily.cleaned_net_sales, 0) < rules.min_daily_net_sales AS is_low_day,
                events.event_date IS NOT NULL AS is_event_day,
                events.event_names,
                events.event_types,
                NOT is_zero_day AND NOT is_low_day
                    AND COALESCE(events.exclude_from_baseline, FALSE) = FALSE AS is_baseline_eligible,
                CONCAT_WS(' · ',
                    CASE WHEN is_zero_day THEN 'zero_day' END,
                    CASE WHEN NOT is_zero_day AND is_low_day THEN 'low_day' END,
                    CASE WHEN COALESCE(events.exclude_from_baseline, FALSE) THEN 'event_day' END
                ) AS day_exclusion_reasons
            FROM raw_daily
            LEFT JOIN clean_daily USING (sale_date)
            JOIN exclusions USING (sale_date)
            LEFT JOIN events_daily AS events ON events.event_date = raw_daily.sale_date
            CROSS JOIN rules;

            CREATE OR REPLACE VIEW weather_observed_daily AS
            SELECT
                weather_date,
                COUNT(*) AS opening_weather_hours,
                AVG(temperature_2m) AS temperature_mean,
                MIN(temperature_2m) AS temperature_min,
                MAX(temperature_2m) AS temperature_max,
                AVG(apparent_temperature) AS apparent_temperature_mean,
                AVG(relative_humidity_2m) AS relative_humidity_mean,
                SUM(precipitation) AS precipitation_sum,
                SUM(rain) AS rain_sum,
                SUM(showers) AS showers_sum,
                SUM(snowfall) AS snowfall_sum,
                SUM(sunshine_duration) / 3600.0 AS sunshine_hours,
                COUNT(*) FILTER (WHERE precipitation > 0.1) AS rainy_hours,
                COUNT(*) FILTER (WHERE sunshine_duration >= 1800) AS sunny_hours,
                COUNT(*) FILTER (WHERE cloud_cover >= 80) AS overcast_hours,
                AVG(cloud_cover) AS cloud_cover_mean,
                AVG(shortwave_radiation) AS shortwave_radiation_mean,
                AVG(wind_speed_10m) AS wind_speed_mean,
                MAX(wind_speed_10m) AS wind_speed_max,
                MAX(wind_gusts_10m) AS wind_gusts_max,
                BOOL_OR(is_thunder) AS has_thunder,
                ARG_MAX(weather_type, CASE weather_type
                    WHEN 'thunderstorm' THEN 8 WHEN 'snow' THEN 7 WHEN 'showers' THEN 6
                    WHEN 'rain' THEN 5 WHEN 'drizzle' THEN 4 WHEN 'fog' THEN 3
                    WHEN 'cloudy' THEN 2 WHEN 'clear' THEN 1 ELSE 0 END
                ) AS dominant_weather_type
            FROM weather_observed_hourly
            WHERE weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date;

            CREATE OR REPLACE VIEW weather_observed_dayparts AS
            SELECT
                weather_date,
                CASE
                    WHEN weather_hour BETWEEN 8 AND 10 THEN 'morning'
                    WHEN weather_hour BETWEEN 11 AND 13 THEN 'lunch'
                    WHEN weather_hour BETWEEN 14 AND 17 THEN 'afternoon'
                    WHEN weather_hour BETWEEN 18 AND 21 THEN 'evening'
                END AS daypart,
                COUNT(*) AS weather_hours,
                AVG(temperature_2m) AS temperature_mean,
                AVG(apparent_temperature) AS apparent_temperature_mean,
                SUM(precipitation) AS precipitation_sum,
                SUM(rain) AS rain_sum,
                SUM(showers) AS showers_sum,
                SUM(sunshine_duration) / 3600.0 AS sunshine_hours,
                COUNT(*) FILTER (WHERE precipitation > 0.1) AS rainy_hours,
                COUNT(*) FILTER (WHERE sunshine_duration >= 1800) AS sunny_hours,
                COUNT(*) FILTER (WHERE cloud_cover >= 80) AS overcast_hours,
                AVG(cloud_cover) AS cloud_cover_mean,
                AVG(wind_speed_10m) AS wind_speed_mean,
                MAX(wind_gusts_10m) AS wind_gusts_max,
                BOOL_OR(is_thunder) AS has_thunder,
                ARG_MAX(weather_type, CASE weather_type
                    WHEN 'thunderstorm' THEN 8 WHEN 'snow' THEN 7 WHEN 'showers' THEN 6
                    WHEN 'rain' THEN 5 WHEN 'drizzle' THEN 4 WHEN 'fog' THEN 3
                    WHEN 'cloudy' THEN 2 WHEN 'clear' THEN 1 ELSE 0 END
                ) AS dominant_weather_type
            FROM weather_observed_hourly
            WHERE weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date, daypart;

            CREATE OR REPLACE VIEW weather_forecast_latest_hourly AS
            SELECT * EXCLUDE (row_number)
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY weather_date, weather_hour ORDER BY forecast_run_at DESC
                ) AS row_number
                FROM weather_forecast_hourly
            )
            WHERE row_number = 1;

            CREATE OR REPLACE VIEW weather_forecast_daily AS
            SELECT
                weather_date,
                MAX(forecast_run_at) AS forecast_run_at,
                COUNT(*) AS opening_weather_hours,
                AVG(temperature_2m) AS temperature_mean,
                MIN(temperature_2m) AS temperature_min,
                MAX(temperature_2m) AS temperature_max,
                AVG(apparent_temperature) AS apparent_temperature_mean,
                AVG(relative_humidity_2m) AS relative_humidity_mean,
                SUM(precipitation) AS precipitation_sum,
                AVG(precipitation_probability) AS precipitation_probability_mean,
                MAX(precipitation_probability) AS precipitation_probability_max,
                SUM(rain) AS rain_sum,
                SUM(showers) AS showers_sum,
                SUM(snowfall) AS snowfall_sum,
                SUM(sunshine_duration) / 3600.0 AS sunshine_hours,
                COUNT(*) FILTER (WHERE precipitation > 0.1) AS rainy_hours,
                COUNT(*) FILTER (WHERE sunshine_duration >= 1800) AS sunny_hours,
                COUNT(*) FILTER (WHERE cloud_cover >= 80) AS overcast_hours,
                AVG(cloud_cover) AS cloud_cover_mean,
                AVG(shortwave_radiation) AS shortwave_radiation_mean,
                AVG(wind_speed_10m) AS wind_speed_mean,
                MAX(wind_speed_10m) AS wind_speed_max,
                MAX(wind_gusts_10m) AS wind_gusts_max,
                BOOL_OR(is_thunder) AS has_thunder,
                ARG_MAX(weather_type, CASE weather_type
                    WHEN 'thunderstorm' THEN 8 WHEN 'snow' THEN 7 WHEN 'showers' THEN 6
                    WHEN 'rain' THEN 5 WHEN 'drizzle' THEN 4 WHEN 'fog' THEN 3
                    WHEN 'cloudy' THEN 2 WHEN 'clear' THEN 1 ELSE 0 END
                ) AS dominant_weather_type
            FROM weather_forecast_latest_hourly
            WHERE weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date;

            CREATE OR REPLACE VIEW weather_forecast_dayparts AS
            SELECT
                weather_date,
                MAX(forecast_run_at) AS forecast_run_at,
                CASE
                    WHEN weather_hour BETWEEN 8 AND 10 THEN 'morning'
                    WHEN weather_hour BETWEEN 11 AND 13 THEN 'lunch'
                    WHEN weather_hour BETWEEN 14 AND 17 THEN 'afternoon'
                    WHEN weather_hour BETWEEN 18 AND 21 THEN 'evening'
                END AS daypart,
                COUNT(*) AS weather_hours,
                AVG(temperature_2m) AS temperature_mean,
                AVG(apparent_temperature) AS apparent_temperature_mean,
                SUM(precipitation) AS precipitation_sum,
                AVG(precipitation_probability) AS precipitation_probability_mean,
                MAX(precipitation_probability) AS precipitation_probability_max,
                SUM(rain) AS rain_sum,
                SUM(showers) AS showers_sum,
                SUM(sunshine_duration) / 3600.0 AS sunshine_hours,
                COUNT(*) FILTER (WHERE precipitation > 0.1) AS rainy_hours,
                COUNT(*) FILTER (WHERE sunshine_duration >= 1800) AS sunny_hours,
                COUNT(*) FILTER (WHERE cloud_cover >= 80) AS overcast_hours,
                AVG(cloud_cover) AS cloud_cover_mean,
                AVG(wind_speed_10m) AS wind_speed_mean,
                MAX(wind_gusts_10m) AS wind_gusts_max,
                BOOL_OR(is_thunder) AS has_thunder,
                ARG_MAX(weather_type, CASE weather_type
                    WHEN 'thunderstorm' THEN 8 WHEN 'snow' THEN 7 WHEN 'showers' THEN 6
                    WHEN 'rain' THEN 5 WHEN 'drizzle' THEN 4 WHEN 'fog' THEN 3
                    WHEN 'cloudy' THEN 2 WHEN 'clear' THEN 1 ELSE 0 END
                ) AS dominant_weather_type
            FROM weather_forecast_latest_hourly
            WHERE weather_hour >= 8 AND weather_hour < 22
            GROUP BY weather_date, daypart;

            CREATE OR REPLACE VIEW features_training_sale_lines AS
            SELECT
                a.*,
                COALESCE(c.is_public_holiday, FALSE) AS is_public_holiday,
                COALESCE(c.is_observance, FALSE) AS is_observance,
                COALESCE(c.is_day_off, FALSE) AS is_day_off,
                COALESCE(c.is_school_holiday, FALSE) AS is_school_holiday,
                COALESCE(c.calendar_event_count, 0) AS calendar_event_count,
                c.calendar_event_names,
                w.temperature_2m,
                w.apparent_temperature,
                w.relative_humidity_2m,
                w.precipitation,
                COALESCE(w.precipitation, 0) > 0.1 AS is_rainy,
                w.rain,
                w.showers,
                w.snowfall,
                w.weather_code,
                w.weather_type,
                w.is_thunder,
                w.cloud_cover,
                COALESCE(w.cloud_cover, 0) >= 80 AS is_overcast,
                w.sunshine_duration,
                COALESCE(w.sunshine_duration, 0) >= 1800 AS is_sunny,
                w.shortwave_radiation,
                w.wind_speed_10m,
                w.wind_direction_10m,
                w.wind_gusts_10m,
                w.source AS weather_source,
                w.weather_date IS NOT NULL AS has_weather
            FROM analytics_sales AS a
            LEFT JOIN calendar_daily AS c ON c.event_date = a.sale_date
            LEFT JOIN weather_observed_hourly AS w
                ON w.weather_date = a.sale_date
                AND w.weather_hour = a.sale_hour
                AND a.sale_hour >= 8 AND a.sale_hour < 22;

            CREATE OR REPLACE VIEW features_training_daily AS
            SELECT
                d.*,
                COALESCE(c.is_public_holiday, FALSE) AS is_public_holiday,
                COALESCE(c.is_observance, FALSE) AS is_observance,
                COALESCE(c.is_day_off, FALSE) AS is_day_off,
                COALESCE(c.is_school_holiday, FALSE) AS is_school_holiday,
                COALESCE(c.calendar_event_count, 0) AS calendar_event_count,
                c.calendar_event_names,
                w.* EXCLUDE (weather_date)
            FROM analytics_daily AS d
            LEFT JOIN calendar_daily AS c ON c.event_date = d.sale_date
            LEFT JOIN weather_observed_daily AS w ON w.weather_date = d.sale_date;

            CREATE OR REPLACE VIEW features_training_dayparts AS
            WITH sales_by_daypart AS (
                SELECT
                    sale_date,
                    sales_daypart AS daypart,
                    SUM(net_sales) AS net_sales,
                    SUM(units) AS units,
                    COUNT(DISTINCT check_number) AS transactions
                FROM analytics_sales
                WHERE sales_daypart IN ('morning', 'lunch', 'afternoon', 'evening')
                GROUP BY sale_date, sales_daypart
            )
            SELECT
                s.*,
                COALESCE(c.is_public_holiday, FALSE) AS is_public_holiday,
                COALESCE(c.is_observance, FALSE) AS is_observance,
                COALESCE(c.is_day_off, FALSE) AS is_day_off,
                COALESCE(c.is_school_holiday, FALSE) AS is_school_holiday,
                c.calendar_event_names,
                w.* EXCLUDE (weather_date, daypart)
            FROM sales_by_daypart AS s
            LEFT JOIN calendar_daily AS c ON c.event_date = s.sale_date
            LEFT JOIN weather_observed_dayparts AS w
                ON w.weather_date = s.sale_date AND w.daypart = s.daypart;

            CREATE OR REPLACE VIEW features_training_daily_clean AS
            SELECT
                q.sale_date,
                q.cleaned_net_sales AS net_sales,
                q.cleaned_sale_lines AS sale_lines,
                COUNT(DISTINCT s.check_number) AS transactions,
                SUM(s.units) AS units,
                q.raw_net_sales,
                q.outside_hours_lines,
                q.large_check_lines,
                q.reversal_pair_lines,
                q.staff_product_lines,
                q.unmatched_negative_lines,
                w.* EXCLUDE (weather_date)
            FROM training_day_quality AS q
            JOIN training_clean_sales AS s USING (sale_date)
            LEFT JOIN weather_observed_daily AS w ON w.weather_date = q.sale_date
            WHERE q.is_baseline_eligible
            GROUP BY ALL;

            CREATE OR REPLACE VIEW features_training_dayparts_clean AS
            WITH clean_dayparts AS (
                SELECT
                    sale_date,
                    CASE
                        WHEN minute_of_day BETWEEN 480 AND 659 THEN 'morning'
                        WHEN minute_of_day BETWEEN 660 AND 809 THEN 'lunch'
                        WHEN minute_of_day BETWEEN 810 AND 1079 THEN 'afternoon'
                        WHEN minute_of_day BETWEEN 1080 AND 1319 THEN 'evening'
                    END AS daypart,
                    SUM(net_sales) AS net_sales,
                    SUM(units) AS units,
                    COUNT(DISTINCT check_number) AS transactions,
                    COUNT(*) AS sale_lines
                FROM training_clean_sales
                WHERE minute_of_day >= 480 AND minute_of_day < 1320
                GROUP BY sale_date, daypart
            )
            SELECT
                s.*,
                w.* EXCLUDE (weather_date, daypart)
            FROM clean_dayparts AS s
            JOIN training_day_quality AS q USING (sale_date)
            LEFT JOIN weather_observed_dayparts AS w
                ON w.weather_date = s.sale_date AND w.daypart = s.daypart
            WHERE q.is_baseline_eligible;

            CREATE OR REPLACE VIEW features_training_event_days AS
            SELECT
                q.*,
                w.* EXCLUDE (weather_date)
            FROM training_day_quality AS q
            LEFT JOIN weather_observed_daily AS w ON w.weather_date = q.sale_date
            WHERE q.is_event_day;

            CREATE OR REPLACE VIEW features_forecast_daily AS
            SELECT
                w.*,
                COALESCE(c.is_public_holiday, FALSE) AS is_public_holiday,
                COALESCE(c.is_observance, FALSE) AS is_observance,
                COALESCE(c.is_day_off, FALSE) AS is_day_off,
                COALESCE(c.is_school_holiday, FALSE) AS is_school_holiday,
                COALESCE(c.calendar_event_count, 0) AS calendar_event_count,
                c.calendar_event_names
            FROM weather_forecast_daily AS w
            LEFT JOIN calendar_daily AS c ON c.event_date = w.weather_date;

            CREATE OR REPLACE VIEW features_forecast_dayparts AS
            SELECT
                w.*,
                COALESCE(c.is_public_holiday, FALSE) AS is_public_holiday,
                COALESCE(c.is_observance, FALSE) AS is_observance,
                COALESCE(c.is_day_off, FALSE) AS is_day_off,
                COALESCE(c.is_school_holiday, FALSE) AS is_school_holiday,
                c.calendar_event_names
            FROM weather_forecast_dayparts AS w
            LEFT JOIN calendar_daily AS c ON c.event_date = w.weather_date;

            CREATE OR REPLACE VIEW demand_forecast_reconciliation AS
            WITH dayparts AS (
                SELECT
                    forecast_batch_id,
                    target_date,
                    SUM(predicted_net_sales) AS daypart_predicted_net_sales,
                    COUNT(*) AS daypart_count
                FROM demand_forecast_dayparts
                WHERE daypart IN ('morning', 'lunch', 'afternoon', 'evening')
                GROUP BY forecast_batch_id, target_date
            )
            SELECT
                d.forecast_batch_id,
                d.target_date,
                d.predicted_net_sales AS daily_predicted_net_sales,
                p.daypart_predicted_net_sales,
                p.daypart_count,
                p.daypart_predicted_net_sales - d.predicted_net_sales AS absolute_difference,
                ABS(p.daypart_predicted_net_sales - d.predicted_net_sales)
                    / NULLIF(ABS(d.predicted_net_sales), 0) AS relative_difference,
                p.daypart_count = 4
                    AND relative_difference <= 0.10 AS agree_within_10_percent,
                d.model_version AS daily_model_version
            FROM demand_forecast_daily AS d
            LEFT JOIN dayparts AS p USING (forecast_batch_id, target_date);

            CREATE OR REPLACE VIEW planday_shift_dayparts AS
            WITH blocks(daypart, start_minute, end_minute, sort_order) AS (
                VALUES
                    ('morning', 540, 660, 1),
                    ('lunch', 660, 810, 2),
                    ('afternoon', 810, 1080, 3),
                    ('evening', 1080, 1320, 4)
            ),
            shift_overlaps AS (
                SELECT
                    s.*,
                    c.duration_hours,
                    c.labor_cost,
                    blocks.daypart,
                    blocks.sort_order,
                    GREATEST(
                        DATE_DIFF(
                            'second',
                            GREATEST(
                                s.start_at_local,
                                CAST(s.shift_date AS TIMESTAMP)
                                    + blocks.start_minute * INTERVAL 1 MINUTE
                            ),
                            LEAST(
                                s.end_at_local,
                                CAST(s.shift_date AS TIMESTAMP)
                                    + blocks.end_minute * INTERVAL 1 MINUTE
                            )
                        ),
                        0
                    ) / 3600.0 AS raw_overlap_hours,
                    DATE_DIFF('second', s.start_at_local, s.end_at_local) / 3600.0
                        AS raw_shift_hours
                FROM planday_shifts AS s
                CROSS JOIN blocks
                LEFT JOIN planday_shift_costs AS c USING (shift_id)
                WHERE s.start_at_local IS NOT NULL AND s.end_at_local IS NOT NULL
                  AND s.employee_id IS NOT NULL
                  AND COALESCE(s.shift_status, '') != 'Open'
            )
            SELECT
                shift_id,
                shift_date,
                daypart,
                sort_order,
                employee_id,
                employee_group_id,
                department_id,
                shift_status,
                raw_overlap_hours,
                raw_overlap_hours
                    * COALESCE(duration_hours / NULLIF(raw_shift_hours, 0), 1)
                    AS planned_staff_hours,
                labor_cost * raw_overlap_hours / NULLIF(raw_shift_hours, 0)
                    AS planned_labor_cost,
                duration_hours IS NOT NULL AS has_time_and_cost
            FROM shift_overlaps
            WHERE raw_overlap_hours > 0;

            CREATE OR REPLACE VIEW staffing_sales_dayparts AS
            WITH rules AS (
                SELECT * FROM staffing_rules WHERE is_active
                ORDER BY updated_at DESC LIMIT 1
            ),
            scheduled AS (
                SELECT
                    shift_date AS staffing_date,
                    daypart,
                    SUM(planned_staff_hours) AS planned_staff_hours,
                    SUM(planned_labor_cost) AS planned_labor_cost,
                    COUNT(DISTINCT shift_id) AS planned_shifts,
                    COUNT(DISTINCT employee_id) AS planned_employees,
                    BOOL_AND(has_time_and_cost) AS has_complete_time_and_cost
                FROM planday_shift_dayparts
                GROUP BY shift_date, daypart
            ),
            sales AS (
                SELECT
                    sale_date AS staffing_date,
                    CASE
                        WHEN minute_of_day BETWEEN 540 AND 659 THEN 'morning'
                        WHEN minute_of_day BETWEEN 660 AND 809 THEN 'lunch'
                        WHEN minute_of_day BETWEEN 810 AND 1079 THEN 'afternoon'
                        WHEN minute_of_day BETWEEN 1080 AND 1319 THEN 'evening'
                    END AS daypart,
                    SUM(net_sales) AS actual_revenue
                FROM training_clean_sales
                WHERE minute_of_day BETWEEN 540 AND 1319
                GROUP BY sale_date, daypart
            ),
            latest_forecast AS (
                SELECT target_date AS staffing_date, daypart,
                       predicted_net_sales AS forecast_revenue
                FROM (
                    SELECT *, ROW_NUMBER() OVER (
                        PARTITION BY target_date, daypart
                        ORDER BY created_at DESC, forecast_batch_id DESC
                    ) AS row_number
                    FROM demand_forecast_dayparts
                )
                WHERE row_number = 1
            ),
            keys AS (
                SELECT staffing_date, daypart FROM scheduled
                UNION SELECT staffing_date, daypart FROM sales
                UNION SELECT staffing_date, daypart FROM latest_forecast
            )
            SELECT
                keys.staffing_date,
                keys.daypart,
                COALESCE(scheduled.planned_staff_hours, 0) AS planned_staff_hours,
                scheduled.planned_labor_cost,
                COALESCE(scheduled.planned_shifts, 0) AS planned_shifts,
                COALESCE(scheduled.planned_employees, 0) AS planned_employees,
                COALESCE(scheduled.has_complete_time_and_cost, FALSE)
                    AS has_complete_time_and_cost,
                sales.actual_revenue,
                latest_forecast.forecast_revenue,
                rules.revenue_per_staff_hour_target,
                scheduled.planned_staff_hours * rules.revenue_per_staff_hour_target
                    AS target_revenue,
                sales.actual_revenue / NULLIF(scheduled.planned_staff_hours, 0)
                    AS actual_revenue_per_staff_hour,
                latest_forecast.forecast_revenue / NULLIF(scheduled.planned_staff_hours, 0)
                    AS forecast_revenue_per_staff_hour,
                sales.actual_revenue
                    - scheduled.planned_staff_hours * rules.revenue_per_staff_hour_target
                    AS actual_revenue_gap,
                latest_forecast.forecast_revenue
                    - scheduled.planned_staff_hours * rules.revenue_per_staff_hour_target
                    AS forecast_revenue_gap,
                scheduled.planned_labor_cost / NULLIF(sales.actual_revenue, 0) * 100
                    AS actual_labor_cost_percent,
                scheduled.planned_labor_cost / NULLIF(latest_forecast.forecast_revenue, 0) * 100
                    AS forecast_labor_cost_percent,
                CASE
                    WHEN sales.actual_revenue IS NULL THEN 'no_actual'
                    WHEN COALESCE(scheduled.planned_staff_hours, 0) = 0 THEN 'no_schedule'
                    WHEN actual_revenue_per_staff_hour < rules.revenue_per_staff_hour_target
                        THEN 'labor_share_high'
                    WHEN actual_revenue_per_staff_hour > rules.revenue_per_staff_hour_target
                        THEN 'labor_share_low'
                    ELSE 'optimal'
                END AS actual_staffing_status,
                CASE
                    WHEN latest_forecast.forecast_revenue IS NULL THEN 'no_forecast'
                    WHEN COALESCE(scheduled.planned_staff_hours, 0) = 0 THEN 'no_schedule'
                    WHEN forecast_revenue_per_staff_hour < rules.revenue_per_staff_hour_target
                        THEN 'labor_share_high'
                    WHEN forecast_revenue_per_staff_hour > rules.revenue_per_staff_hour_target
                        THEN 'labor_share_low'
                    ELSE 'optimal'
                END AS forecast_staffing_status,
                daypart_rules.duration_hours,
                daypart_rules.minimum_average_headcount,
                daypart_rules.duration_hours * daypart_rules.minimum_average_headcount
                    AS minimum_staff_hours,
                latest_forecast.forecast_revenue
                    / NULLIF(rules.revenue_per_staff_hour_target, 0)
                    AS variable_desired_staff_hours,
                CASE WHEN latest_forecast.forecast_revenue IS NULL THEN NULL ELSE GREATEST(
                    latest_forecast.forecast_revenue
                        / NULLIF(rules.revenue_per_staff_hour_target, 0),
                    daypart_rules.duration_hours * daypart_rules.minimum_average_headcount
                ) END AS desired_staff_hours,
                desired_staff_hours / NULLIF(daypart_rules.duration_hours, 0)
                    AS desired_average_headcount,
                COALESCE(scheduled.planned_staff_hours, 0) - desired_staff_hours
                    AS planned_minus_desired_staff_hours
            FROM keys
            LEFT JOIN scheduled USING (staffing_date, daypart)
            LEFT JOIN sales USING (staffing_date, daypart)
            LEFT JOIN latest_forecast USING (staffing_date, daypart)
            LEFT JOIN staffing_daypart_rules AS daypart_rules
                ON daypart_rules.daypart = keys.daypart AND daypart_rules.is_active
            CROSS JOIN rules;

            CREATE OR REPLACE VIEW staffing_sales_daily AS
            SELECT
                staffing_date,
                SUM(planned_staff_hours) AS planned_staff_hours,
                SUM(planned_labor_cost) AS planned_labor_cost,
                SUM(planned_shifts) AS planned_shift_blocks,
                MAX(planned_employees) AS maximum_simultaneous_employee_count,
                SUM(actual_revenue) AS actual_revenue,
                SUM(forecast_revenue) AS forecast_revenue,
                MAX(revenue_per_staff_hour_target) AS revenue_per_staff_hour_target,
                SUM(target_revenue) AS target_revenue,
                SUM(actual_revenue) / NULLIF(SUM(planned_staff_hours), 0)
                    AS actual_revenue_per_staff_hour,
                SUM(forecast_revenue) / NULLIF(SUM(planned_staff_hours), 0)
                    AS forecast_revenue_per_staff_hour,
                SUM(planned_labor_cost) / NULLIF(SUM(actual_revenue), 0) * 100
                    AS actual_labor_cost_percent,
                SUM(planned_labor_cost) / NULLIF(SUM(forecast_revenue), 0) * 100
                    AS forecast_labor_cost_percent
            FROM staffing_sales_dayparts
            GROUP BY staffing_date;
        """)

    def upsert_products(self, products: Iterable[dict[str, Any]]) -> int:
        rows = list(products)
        now = datetime.now(timezone.utc)
        values = [(
            row["ID"], row.get("name"), row.get("groupid"), row.get("groupname"),
            parse_decimal(row.get("price_1")), parse_decimal(row.get("price_2")),
            parse_decimal(row.get("price_3")), parse_decimal(row.get("price_4")),
            parse_decimal(row.get("price_5")), parse_decimal(row.get("standard_price")),
            parse_decimal(row.get("cost_price")), row.get("EAN_1"), row.get("EAN_2"),
            row.get("description"), json.dumps(row), now,
        ) for row in rows]
        if values:
            self.connection.executemany("""
                INSERT OR REPLACE INTO products VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
        return len(values)

    def upsert_sales(self, sales: Iterable[dict[str, Any]]) -> int:
        rows = list(sales)
        now = datetime.now(timezone.utc)
        values = [(
            row["id"], row.get("chk"), datetime.fromtimestamp(row["unix_timestamp"], timezone.utc),
            row.get("product_id"), row.get("product"), row.get("product_group_id"),
            row.get("product_group"), parse_decimal(row.get("amount")), parse_decimal(row.get("price")),
            parse_decimal(row.get("discount")), row.get("payment_type"), row.get("clerk"),
            row.get("pax"), row.get("department"), row.get("ean_1"), row.get("ean_2"),
            row.get("ean_3"), row.get("ean_4"), json.dumps(row), now,
        ) for row in rows]
        if values:
            self.connection.executemany("""
                INSERT OR REPLACE INTO sales VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, values)
        return len(values)

    def get_synced_through(self, stream: str) -> datetime | None:
        result = self.connection.execute(
            "SELECT synced_through FROM sync_state WHERE stream = ?", [stream]
        ).fetchone()
        return result[0] if result else None

    def set_synced_through(self, stream: str, value: datetime) -> None:
        self.connection.execute("""
            INSERT OR REPLACE INTO sync_state VALUES (?, ?, ?)
        """, [stream, value, datetime.now(timezone.utc)])

    def completed_days(self, stream: str, start: date, end: date) -> set[date]:
        rows = self.connection.execute(
            "SELECT day FROM sync_days WHERE stream = ? AND day >= ? AND day < ?",
            [stream, start, end],
        ).fetchall()
        return {row[0] for row in rows}

    def mark_day_complete(self, stream: str, day: date, row_count: int) -> None:
        self.connection.execute(
            "INSERT OR REPLACE INTO sync_days VALUES (?, ?, ?, ?)",
            [stream, day, row_count, datetime.now(timezone.utc)],
        )

    def record_failure(self, stream: str, day: date, error: str) -> None:
        self.connection.execute(
            "INSERT INTO sync_failures VALUES (?, ?, ?, ?)",
            [stream, day, error[:1000], datetime.now(timezone.utc)],
        )

    def upsert_calendar_events(self, events: Iterable[dict[str, Any]]) -> int:
        rows = list(events)
        now = datetime.now(timezone.utc)
        values = [(
            row["event_date"], row["slug"], row["name"], row["category"],
            row["is_public_holiday"], row["is_observance"], row["is_day_off"],
            row["is_school_holiday"], row.get("source_url"),
            json.dumps(row.get("raw_json", {})), now,
        ) for row in rows]
        if values:
            self.connection.executemany(
                "INSERT OR REPLACE INTO calendar_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                values,
            )
        return len(values)

    def upsert_business_event(
        self,
        event_date: date,
        slug: str,
        name: str,
        event_type: str,
        *,
        exclude_from_baseline: bool = True,
        source_url: str | None = None,
        notes: str | None = None,
    ) -> None:
        self.connection.execute(
            "INSERT OR REPLACE INTO business_events VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [event_date, slug, name, event_type, exclude_from_baseline,
             source_url, notes, datetime.now(timezone.utc)],
        )

    @staticmethod
    def _weather_values(row: dict[str, Any]) -> tuple[Any, ...]:
        return (
            row["weather_date"], row["weather_hour"], row.get("temperature_2m"),
            row.get("apparent_temperature"), row.get("relative_humidity_2m"),
            row.get("precipitation"), row.get("rain"), row.get("showers"),
            row.get("snowfall"), row.get("precipitation_probability"),
            row.get("weather_code"), row.get("weather_type"), row.get("is_thunder"),
            row.get("cloud_cover"), row.get("cloud_cover_low"), row.get("cloud_cover_mid"),
            row.get("cloud_cover_high"), row.get("sunshine_duration"),
            row.get("shortwave_radiation"), row.get("wind_speed_10m"),
            row.get("wind_direction_10m"), row.get("wind_gusts_10m"), row.get("source"),
        )

    def upsert_observed_weather(self, weather: Iterable[dict[str, Any]]) -> int:
        rows = list(weather)
        now = datetime.now(timezone.utc)
        values = [self._weather_values(row) + (now,) for row in rows]
        if values:
            self.connection.executemany(
                "INSERT OR REPLACE INTO weather_observed_hourly VALUES ("
                + ",".join("?" for _ in range(24)) + ")",
                values,
            )
        return len(values)

    def insert_weather_forecast(
        self, forecast_run_at: datetime, weather: Iterable[dict[str, Any]]
    ) -> int:
        rows = list(weather)
        values = [(forecast_run_at,) + self._weather_values(row) for row in rows]
        if values:
            self.connection.executemany(
                "INSERT OR REPLACE INTO weather_forecast_hourly VALUES ("
                + ",".join("?" for _ in range(24)) + ")",
                values,
            )
        return len(values)

    def replace_planday_range(
        self,
        start: date,
        end: date,
        department_id: int,
        employee_group_id: int,
        shifts: Iterable[dict[str, Any]],
        costs: Iterable[dict[str, Any]],
    ) -> None:
        from .planday import parse_duration_hours, parse_local_datetime

        shift_rows = list(shifts)
        cost_rows = list(costs)
        now = datetime.now(timezone.utc)
        self.connection.execute("BEGIN")
        try:
            self.connection.execute("""
                DELETE FROM planday_shift_costs
                WHERE shift_id IN (
                    SELECT shift_id FROM planday_shifts
                    WHERE shift_date BETWEEN ? AND ?
                      AND department_id = ? AND employee_group_id = ?
                )
            """, [start, end, department_id, employee_group_id])
            self.connection.execute("""
                DELETE FROM planday_shifts
                WHERE shift_date BETWEEN ? AND ?
                  AND department_id = ? AND employee_group_id = ?
            """, [start, end, department_id, employee_group_id])
            values = [(
                int(row["id"]), row.get("departmentId"), row.get("employeeId"),
                row.get("employeeGroupId"), row.get("positionId"), row.get("shiftTypeId"),
                row.get("punchClockShiftId"), row.get("status"), row.get("date"),
                parse_local_datetime(row.get("startDateTime")),
                parse_local_datetime(row.get("endDateTime")),
                row.get("dateTimeModified"), json.dumps(row), now,
            ) for row in shift_rows if row.get("id") is not None]
            if values:
                self.connection.executemany(
                    "INSERT OR REPLACE INTO planday_shifts VALUES ("
                    + ",".join("?" for _ in range(14)) + ")",
                    values,
                )
            aggregated: dict[int, dict[str, Any]] = {}
            for row in cost_rows:
                if row.get("shiftId") is None:
                    continue
                shift_id = int(row["shiftId"])
                entry = aggregated.setdefault(shift_id, {
                    "duration_hours": 0.0, "labor_cost": 0.0, "row": row
                })
                entry["duration_hours"] += parse_duration_hours(row.get("duration")) or 0
                entry["labor_cost"] += float(row.get("cost") or 0)
            cost_values = [(
                shift_id, entry["duration_hours"], entry["labor_cost"],
                entry["row"].get("employeeId"), entry["row"].get("date"),
                entry["row"].get("shiftTypeId"), entry["row"].get("positionId"),
                json.dumps(entry["row"]), now,
            ) for shift_id, entry in aggregated.items()]
            if cost_values:
                self.connection.executemany(
                    "INSERT OR REPLACE INTO planday_shift_costs VALUES ("
                    + ",".join("?" for _ in range(9)) + ")",
                    cost_values,
                )
            self.connection.execute("COMMIT")
        except Exception:
            self.connection.execute("ROLLBACK")
            raise
