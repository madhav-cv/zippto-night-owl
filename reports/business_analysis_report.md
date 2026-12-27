# Zippto Night Owl — Phase 3: SQL Business Analysis

## Scope and source

This report answers the 12 questions from `questions.md` using the cleaned
tables in `data/processed/`. The SQLite database is
`data/zippto_night_owl.db`. The original archive was used only for questions
10 and 11, which explicitly ask for raw duplicate and UTC-stamp counts.

## Definitions

- Night: IST hour 00:00–03:59 (inclusive).
- Everything else is day.
- Since launch: `created_at` date on or after 28 September 2026.
- Delivered-only denominator and numerator rules are used for questions 1,
  3, 4, 5, 6, 7, 8, and 12.
- Refund rows remain negative; refunds are included in net GMV and separate
  refund-rate calculations. Cancelled rows are excluded from order business
  metrics.

## SQLite import verification

| Cleaned source | Source rows | Imported rows |
|---|---:|---:|
| `customers.csv` | 42,000 | 42,000 |
| `stores.csv` | 28 | 28 |
| `riders.csv` | 240 | 240 |
| `experiment_assignment.csv` | 42,000 | 42,000 |
| `cost_rider_by_hour.csv` | 24 | 24 |
| `orders.csv` | 335,647 | 335,647 |

All import counts match. Foreign-key checks passed, no orphan order references
remain, no test rows remain, and no duplicate order IDs remain.

## 1. Delivered Orders

### SQL

```sql
-- Question 1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders
FROM orders
WHERE status = 'DELIVERED';
```

### Actual result

`316981`

### Interpretation

This counts the cleaned `DELIVERED` order rows across all 16 weeks.

Output: [`q01_delivered_orders.csv`](../../data/processed/analysis_outputs/q01_delivered_orders.csv)

## 2. Net Gmv By City

### SQL

```sql
-- Question 2: Net GMV (GMV minus refunds) by city since launch, ranked descending.
WITH net_gmv AS (
    SELECT
        city,
        ROUND(SUM(gmv), 2) AS net_gmv_inr
    FROM orders
    WHERE substr(created_at, 1, 10) >= '2026-09-28'
      AND status IN ('DELIVERED', 'REFUNDED')
    GROUP BY city
)
SELECT
    city,
    net_gmv_inr,
    RANK() OVER (ORDER BY net_gmv_inr DESC) AS city_rank
FROM net_gmv
ORDER BY net_gmv_inr DESC, city;
```

### Actual result

| city | net_gmv_inr | city_rank |
| --- | --- | --- |
| Bengaluru | 32119888.75 | 1 |
| Mumbai | 29161024.59 | 2 |
| Gurugram | 17013914.02 | 3 |
| Hyderabad | 16812980.89 | 4 |

### Interpretation

Net GMV sums delivered positive GMV and refunded negative GMV since launch, grouped and ranked by city.

Output: [`q02_net_gmv_by_city.csv`](../../data/processed/analysis_outputs/q02_net_gmv_by_city.csv)

## 3. Night Order Share

### SQL

```sql
-- Question 3: Share of delivered orders since launch that are night orders.
WITH delivered_since_launch AS (
    SELECT
        *,
        CASE
            WHEN CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
            THEN 'night'
            ELSE 'day'
        END AS day_part
    FROM orders
    WHERE status = 'DELIVERED'
      AND substr(created_at, 1, 10) >= '2026-09-28'
)
SELECT
    COUNT(*) AS delivered_orders_since_launch,
    SUM(CASE WHEN day_part = 'night' THEN 1 ELSE 0 END) AS night_orders,
    ROUND(
        100.0 * SUM(CASE WHEN day_part = 'night' THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS night_order_share_pct
FROM delivered_since_launch;
```

### Actual result

| delivered_orders_since_launch | night_orders | night_order_share_pct |
| --- | --- | --- |
| 173726.0 | 29343.0 | 16.89 |

### Interpretation

The denominator is delivered orders since launch. The hour is read from the IST timestamp in 00:00–03:59.

Output: [`q03_night_order_share.csv`](../../data/processed/analysis_outputs/q03_night_order_share.csv)

## 4. Average Gmv

### SQL

```sql
-- Question 4: Average GMV for night and day delivered orders since launch.
SELECT
    CASE
        WHEN CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
        THEN 'night'
        ELSE 'day'
    END AS day_part,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS average_gmv_inr
FROM orders
WHERE status = 'DELIVERED'
  AND substr(created_at, 1, 10) >= '2026-09-28'
GROUP BY day_part
ORDER BY CASE WHEN day_part = 'night' THEN 0 ELSE 1 END;
```

### Actual result

| day_part | delivered_orders | average_gmv_inr |
| --- | --- | --- |
| night | 29343 | 475.08 |
| day | 144383 | 575.3 |

### Interpretation

The average is over cleaned delivered GMV, with cancelled and refunded rows excluded.

Output: [`q04_average_gmv.csv`](../../data/processed/analysis_outputs/q04_average_gmv.csv)

## 5. On Time Percentage

### SQL

```sql
-- Question 5: On-time percentage for night and day delivered orders since launch.
SELECT
    CASE
        WHEN CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
        THEN 'night'
        ELSE 'day'
    END AS day_part,
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(
        100.0 * SUM(CASE WHEN delivered_minutes <= promised_minutes THEN 1 ELSE 0 END)
        / COUNT(*),
        2
    ) AS on_time_pct
FROM orders
WHERE status = 'DELIVERED'
  AND substr(created_at, 1, 10) >= '2026-09-28'
  AND delivered_minutes IS NOT NULL
  AND promised_minutes IS NOT NULL
GROUP BY day_part
ORDER BY CASE WHEN day_part = 'night' THEN 0 ELSE 1 END;
```

### Actual result

| day_part | delivered_orders | on_time_orders | on_time_pct |
| --- | --- | --- | --- |
| night | 29343 | 23566 | 80.31 |
| day | 144383 | 96136 | 66.58 |

### Interpretation

An order is on time when `delivered_minutes <= promised_minutes`; only delivered rows with both values present are included.

Output: [`q05_on_time_percentage.csv`](../../data/processed/analysis_outputs/q05_on_time_percentage.csv)

## 6. Contribution Margin

### SQL

```sql
-- Question 6: Contribution margin per delivered order by night/day since launch.
-- The fixed night-store cost covers every night-enabled store-night in the
-- launch period, including zero-order store-nights. It is allocated only to
-- night orders, at the total store-night cost divided by night-order count.
WITH RECURSIVE
launch_dates(store_date) AS (
    VALUES ('2026-09-28')
    UNION ALL
    SELECT date(store_date, '+1 day')
    FROM launch_dates
    WHERE store_date < (
        SELECT substr(MAX(created_at), 1, 10)
        FROM orders
        WHERE status = 'DELIVERED'
          AND substr(created_at, 1, 10) >= '2026-09-28'
    )
),
night_store_nights AS (
    SELECT COUNT(*) AS store_night_count
    FROM stores
    CROSS JOIN launch_dates
    WHERE night_enabled = 1
),
constants AS (
    SELECT
        gross_margin_on_goods,
        packaging_cost_per_order,
        night_store_cost_per_store_per_night_inr
    FROM cost_sheet
    WHERE id = 1
),
orders_with_margin AS (
    SELECT
        o.order_id,
        CASE
            WHEN CAST(substr(o.created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
            THEN 'night'
            ELSE 'day'
        END AS day_part,
        c.gross_margin_on_goods * (o.gmv - o.discount)
        + o.delivery_fee AS net_revenue,
        r.rider_cost_per_order,
        c.packaging_cost_per_order
    FROM orders o
    JOIN cost_rider_by_hour r
      ON r.hour = CAST(substr(o.created_at, 12, 2) AS INTEGER)
    CROSS JOIN constants c
    WHERE o.status = 'DELIVERED'
      AND substr(o.created_at, 1, 10) >= '2026-09-28'
),
night_totals AS (
    SELECT COUNT(*) AS night_order_count
    FROM orders_with_margin
    WHERE day_part = 'night'
),
margin_summary AS (
    SELECT
        o.day_part,
        COUNT(*) AS delivered_orders,
        AVG(o.net_revenue - o.rider_cost_per_order - o.packaging_cost_per_order) AS base_margin,
        n.store_night_count,
        nt.night_order_count,
        (n.store_night_count * c.night_store_cost_per_store_per_night_inr) AS total_night_store_cost,
        c.night_store_cost_per_store_per_night_inr
    FROM orders_with_margin o
    CROSS JOIN night_store_nights n
    CROSS JOIN night_totals nt
    CROSS JOIN constants c
    GROUP BY o.day_part, n.store_night_count, nt.night_order_count,
             c.night_store_cost_per_store_per_night_inr
)
SELECT
    day_part,
    delivered_orders,
    store_night_count,
    night_order_count,
    ROUND(total_night_store_cost, 2) AS total_night_store_cost_inr,
    ROUND(
        base_margin
        - CASE
            WHEN day_part = 'night'
            THEN 1.0 * total_night_store_cost / night_order_count
            ELSE 0
          END,
        2
    ) AS contribution_margin_per_order_inr
FROM margin_summary
ORDER BY CASE WHEN day_part = 'night' THEN 0 ELSE 1 END;
```

### Actual result

| day_part | delivered_orders | store_night_count | night_order_count | total_night_store_cost_inr | contribution_margin_per_order_inr |
| --- | --- | --- | --- | --- | --- |
| night | 29343 | 896 | 29343 | 2060800.0 | -21.52 |
| day | 144383 | 896 | 29343 | 2060800.0 | 97.17 |

### Interpretation

Net revenue is 22% of (GMV - discount) plus delivery fee. Rider cost varies by IST hour and packaging is INR 7. The allocated night-store cost uses all launch-period nights for all 16 night-enabled stores, divided across delivered night orders. This includes zero-order store-nights in the fixed-cost numerator.

Output: [`q06_contribution_margin.csv`](../../data/processed/analysis_outputs/q06_contribution_margin.csv)

## 7. Negative City Margin

### SQL

```sql
-- Question 7: City with the most negative contribution margin per night order.
WITH RECURSIVE
launch_dates(store_date) AS (
    VALUES ('2026-09-28')
    UNION ALL
    SELECT date(store_date, '+1 day')
    FROM launch_dates
    WHERE store_date < (
        SELECT substr(MAX(created_at), 1, 10)
        FROM orders
        WHERE status = 'DELIVERED'
          AND substr(created_at, 1, 10) >= '2026-09-28'
    )
),
constants AS (
    SELECT
        gross_margin_on_goods,
        packaging_cost_per_order,
        night_store_cost_per_store_per_night_inr
    FROM cost_sheet
    WHERE id = 1
),
night_city_orders AS (
    SELECT
        o.city,
        o.order_id,
        c.gross_margin_on_goods * (o.gmv - o.discount)
        + o.delivery_fee
        - r.rider_cost_per_order
        - c.packaging_cost_per_order AS base_margin
    FROM orders o
    JOIN cost_rider_by_hour r
      ON r.hour = CAST(substr(o.created_at, 12, 2) AS INTEGER)
    CROSS JOIN constants c
    WHERE o.status = 'DELIVERED'
      AND substr(o.created_at, 1, 10) >= '2026-09-28'
      AND CAST(substr(o.created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
),
city_counts AS (
    SELECT city, COUNT(*) AS night_orders
    FROM night_city_orders
    GROUP BY city
),
city_store_cost AS (
    SELECT
        s.city,
        COUNT(DISTINCT s.store_id) * (
            SELECT COUNT(*) FROM launch_dates
        ) * c.night_store_cost_per_store_per_night_inr AS total_night_store_cost
    FROM stores s
    CROSS JOIN constants c
    WHERE s.night_enabled = 1
    GROUP BY s.city, c.night_store_cost_per_store_per_night_inr
),
city_margins AS (
    SELECT
        n.city,
        c.night_orders,
        ROUND(
            AVG(n.base_margin)
            - COALESCE(s.total_night_store_cost, 0) * 1.0 / c.night_orders,
            2
        ) AS contribution_margin_per_night_order_inr
    FROM night_city_orders n
    JOIN city_counts c ON c.city = n.city
    LEFT JOIN city_store_cost s ON s.city = n.city
    GROUP BY n.city, c.night_orders, s.total_night_store_cost
)
SELECT *
FROM city_margins
ORDER BY contribution_margin_per_night_order_inr ASC, city ASC;
```

### Actual result

| city | night_orders | contribution_margin_per_night_order_inr |
| --- | --- | --- |
| Hyderabad | 5061 | -52.14 |
| Gurugram | 5239 | -50.65 |
| Mumbai | 8973 | -9.41 |
| Bengaluru | 10070 | -1.77 |

### Interpretation

The city with the lowest night contribution margin subtracts that city’s night-enabled store-night cost, allocated over its delivered night orders.

Output: [`q07_negative_city_margin.csv`](../../data/processed/analysis_outputs/q07_negative_city_margin.csv)

## 8. Night Repeat Rate

### SQL

```sql
-- Question 8: Night repeat rate among customers with at least one night delivered order.
WITH customer_nights AS (
    SELECT
        customer_id,
        COUNT(DISTINCT order_id) AS night_orders
    FROM orders
    WHERE status = 'DELIVERED'
      AND substr(created_at, 1, 10) >= '2026-09-28'
      AND CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS customers_with_night_orders,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS customers_with_two_or_more_night_orders,
    ROUND(
        100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS night_repeat_rate_pct
FROM customer_nights;
```

### Actual result

| customers_with_night_orders | customers_with_two_or_more_night_orders | night_repeat_rate_pct |
| --- | --- | --- |
| 8968.0 | 7687.0 | 85.72 |

### Interpretation

The numerator consists of customers with at least two distinct delivered night order IDs; the denominator is every customer with at least one delivered night order.

Output: [`q08_night_repeat_rate.csv`](../../data/processed/analysis_outputs/q08_night_repeat_rate.csv)

## 9. Refund Rate

### SQL

```sql
-- Question 9: Refunded GMV as a percentage of delivered GMV by night/day since launch.
WITH order_activity AS (
    SELECT
        CASE
            WHEN CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
            THEN 'night'
            ELSE 'day'
        END AS day_part,
        CASE WHEN status = 'DELIVERED' THEN gmv ELSE 0.0 END AS delivered_gmv,
        CASE WHEN status = 'REFUNDED' THEN ABS(gmv) ELSE 0.0 END AS refunded_gmv
    FROM orders
    WHERE substr(created_at, 1, 10) >= '2026-09-28'
      AND status IN ('DELIVERED', 'REFUNDED')
)
SELECT
    day_part,
    ROUND(SUM(delivered_gmv), 2) AS delivered_gmv_inr,
    ROUND(SUM(refunded_gmv), 2) AS refunded_gmv_inr,
    ROUND(
        100.0 * SUM(refunded_gmv) / NULLIF(SUM(delivered_gmv), 0),
        2
    ) AS refund_rate_pct
FROM order_activity
GROUP BY day_part
ORDER BY CASE WHEN day_part = 'night' THEN 0 ELSE 1 END;
```

### Actual result

| day_part | delivered_gmv_inr | refunded_gmv_inr | refund_rate_pct |
| --- | --- | --- | --- |
| night | 13940154.26 | 517112.52 | 3.71 |
| day | 83063651.18 | 1378884.67 | 1.66 |

### Interpretation

Refunded GMV is the absolute value of refunded negative GMV. The denominator is delivered GMV. It is reported separately for 00:00–03:59 night versus day.

Output: [`q09_refund_rate.csv`](../../data/processed/analysis_outputs/q09_refund_rate.csv)

## 10. Duplicate Rows Removed

### SQL

```sql
-- Question 10: Duplicate order rows removed during cleaning.
SELECT value AS duplicate_order_rows_removed
FROM cleaning_metadata
WHERE metric = 'duplicate_order_rows_removed';
```

### Actual result

`3702`

### Interpretation

The result is the 3,702 extra repeated order-ID rows removed through exact and verified normalized duplicate handling.

Output: [`q10_duplicate_rows_removed.csv`](../../data/processed/analysis_outputs/q10_duplicate_rows_removed.csv)

## 11. Raw Utc Timestamp Rows

### SQL

```sql
-- Question 11: Raw rows whose created_at timestamp was UTC-stamped.
SELECT value AS raw_rows_with_utc_timestamp
FROM cleaning_metadata
WHERE metric = 'raw_utc_timestamp_rows';
```

### Actual result

`102224`

### Interpretation

The result counts raw Z-suffixed UTC-stamped rows in `legacy_pos`, read from the original archive for this raw-format question.

Output: [`q11_raw_utc_timestamp_rows.csv`](../../data/processed/analysis_outputs/q11_raw_utc_timestamp_rows.csv)

## 12. Experiment

### SQL

```sql
-- Question 12: Night delivered orders per assigned user and lift by experiment group.
WITH assigned_users AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
night_orders AS (
    SELECT customer_id, COUNT(DISTINCT order_id) AS night_orders
    FROM orders
    WHERE status = 'DELIVERED'
      AND substr(created_at, 1, 10) >= '2026-09-28'
      AND CAST(substr(created_at, 12, 2) AS INTEGER) BETWEEN 0 AND 3
    GROUP BY customer_id
),
group_totals AS (
    SELECT
        e.experiment_group,
        a.assigned_users,
        COUNT(n.customer_id) AS users_with_night_orders,
        SUM(COALESCE(n.night_orders, 0)) AS night_orders
    FROM experiment_assignment e
    JOIN assigned_users a ON a.experiment_group = e.experiment_group
    LEFT JOIN night_orders n ON n.customer_id = e.customer_id
    GROUP BY e.experiment_group, a.assigned_users
),
rates AS (
    SELECT
        experiment_group,
        assigned_users,
        users_with_night_orders,
        night_orders,
        ROUND(1.0 * night_orders / assigned_users, 4) AS night_orders_per_assigned_user
    FROM group_totals
)
SELECT
    r.*,
    ROUND(
        100.0 * (
            r.night_orders_per_assigned_user
            / NULLIF((SELECT night_orders_per_assigned_user FROM rates WHERE experiment_group = 'control'), 0)
            - 1
        ),
        2
    ) AS lift_pct_vs_control
FROM rates r
ORDER BY CASE WHEN experiment_group = 'free_delivery' THEN 0 ELSE 1 END;
```

### Actual result

| experiment_group | assigned_users | users_with_night_orders | night_orders | night_orders_per_assigned_user | lift_pct_vs_control |
| --- | --- | --- | --- | --- | --- |
| free_delivery | 21098 | 4542 | 15754 | 0.7467 | 14.86 |
| control | 20902 | 4426 | 13589 | 0.6501 | 0.0 |

### Interpretation

Night orders are counted per assigned customer for delivered orders since launch. Lift is free delivery relative to control.

Output: [`q12_experiment.csv`](../../data/processed/analysis_outputs/q12_experiment.csv)

## Assumptions and edge cases

- Refund GMV is negative in the cleaned order table. Net GMV therefore adds
  refunded GMV directly; refund rate uses absolute refunded GMV as the
  numerator and delivered GMV as the denominator.
- Repeated refund/order representations were already normalized in Phase 2.
  The SQL uses cleaned refund rows and does not strip `-R` IDs again.
- Missing `delivered_minutes` and `promo_code` are left as null. Only delivered
  rows with both delivered and promised minutes are used for on-time percent.
- Store-night cost is estimated at all night-enabled store-nights since launch
  through the last delivered order date. It is not a row-level rate or a
  substitute for observed store-night costs.
- Q10 is derived from raw repeated-ID extra rows (3,702), while Q11 is derived
  from raw Z-suffixed timestamps (102,224). These two raw metadata questions
  are intentionally not recalculated from cleaned-only order counts.

## Validation

The named SQL queries were executed against SQLite and exported to
`data/processed/analysis_outputs/`. Row counts, refund signs, foreign keys,
duplicate IDs, test rows, and source/import counts were checked in the database
creation script.

No business dashboard or Phase 4 analysis is included.
