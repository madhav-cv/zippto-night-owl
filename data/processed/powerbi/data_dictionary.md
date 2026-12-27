# Zippto Night Owl — Power BI Data Dictionary

| Table/export | Metric or column | Data type | Definition |
|---|---|---|---|
| `fact_orders` | `order_id` | Text | Primary key for one cleaned order transaction. |
| `fact_orders` | `customer_id` | Text | Foreign key to dim_customer. |
| `fact_orders` | `store_id` | Text | Foreign key to dim_store. |
| `fact_orders` | `rider_id` | Text | Foreign key to dim_rider. |
| `fact_orders` | `city` | Text | Canonical city name. |
| `fact_orders` | `created_at_ist` | Text | Timezone-aware IST order timestamp. |
| `fact_orders` | `order_date` | Date | IST calendar date. |
| `fact_orders` | `order_hour` | Integer | IST hour 0-23. |
| `fact_orders` | `day_part` | Text | Night for hours 0-3; otherwise day. |
| `fact_orders` | `status` | Text | DELIVERED, REFUNDED, or CANCELLED. |
| `fact_orders` | `gmv` | Currency | Original cleaned GMV; refunds are negative. |
| `fact_orders` | `discount` | Currency | Order discount. |
| `fact_orders` | `delivery_fee` | Currency | Order delivery fee. |
| `fact_orders` | `promised_minutes` | Integer | Promised delivery minutes. |
| `fact_orders` | `delivered_minutes` | Decimal | Actual delivery minutes; null is status-meaningful. |
| `fact_orders` | `is_delivered` | Boolean | True when status equals DELIVERED. |
| `fact_orders` | `is_refund` | Boolean | True when status equals REFUNDED. |
| `fact_orders` | `is_cancelled` | Boolean | True when status equals CANCELLED. |
| `fact_orders` | `is_on_time` | Boolean | Delivered and delivered_minutes <= promised_minutes. |
| `fact_orders` | `is_since_launch` | Boolean | IST date is at or after 2026-09-28. |
| `executive_kpis` | `night_order_share_pct` | Percentage | Night delivered orders / delivered orders since launch. |
| `executive_kpis` | `night_repeat_rate_pct` | Percentage | Customers with 2+ night orders / customers with 1+ night orders. |
| `city_profitability` | `net_gmv_inr` | Currency | Delivered GMV plus refunded negative GMV since launch. |
| `city_profitability` | `night_contribution_margin_per_order_inr` | Currency | Night base margin minus allocated city night-store cost, divided by night orders. |
| `hourly_performance` | `on_time_pct` | Percentage | On-time delivered rows with timing available / delivered rows with timing available. |
| `hourly_performance` | `refund_rate_pct` | Percentage | Absolute refund GMV / delivered GMV in the aggregation grain. |
| `night_vs_day` | `contribution_margin_per_order_inr` | Currency | Night/day base margin after the exact fixed night-store allocation. |
| `refunds` | `refund_rows` | Integer | Count of cleaned REFUNDED rows. |
| `refunds` | `refunded_gmv_inr` | Currency | Absolute value of refunded negative GMV. |
| `experiment_customer_level` | `night_orders` | Integer | Distinct delivered night order IDs for one assigned customer since launch. |
| `experiment_customer_level` | `has_night_order` | Integer | 1 if night_orders >= 1; 0 is retained. |
| `experiment_results` | `orders_per_assigned_user` | Decimal | Night delivered orders / all assigned users in the group. |
| `experiment_results` | `relative_lift_pct` | Percentage | (Treatment/control - 1) * 100. |
| `experiment_results` | `proportion_point_lift` | Decimal | Treatment share minus control share; not a percentage lift. |