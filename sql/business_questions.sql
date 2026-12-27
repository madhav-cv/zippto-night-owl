-- @query: q01_delivered_orders
-- Question 1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders
FROM orders
WHERE status = 'DELIVERED';

-- @query: q02_net_gmv_by_city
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

-- @query: q03_night_order_share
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

-- @query: q04_average_gmv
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

-- @query: q05_on_time_percentage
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

-- @query: q06_contribution_margin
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

-- @query: q07_negative_city_margin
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

-- @query: q08_night_repeat_rate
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

-- @query: q09_refund_rate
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

-- @query: q10_duplicate_rows_removed
-- Question 10: Duplicate order rows removed during cleaning.
SELECT value AS duplicate_order_rows_removed
FROM cleaning_metadata
WHERE metric = 'duplicate_order_rows_removed';

-- @query: q11_raw_utc_timestamp_rows
-- Question 11: Raw rows whose created_at timestamp was UTC-stamped.
SELECT value AS raw_rows_with_utc_timestamp
FROM cleaning_metadata
WHERE metric = 'raw_utc_timestamp_rows';

-- @query: q12_experiment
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
