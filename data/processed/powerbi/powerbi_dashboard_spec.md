# Zippto Night Owl — Power BI Dashboard Specification

## Data model

Load the CSV exports in `data/processed/powerbi/` using these relationships:

- `fact_orders[customer_id]` -> `dim_customer[customer_id]`
- `fact_orders[store_id]` -> `dim_store[store_id]`
- `fact_orders[rider_id]` -> `dim_rider[rider_id]`
- `fact_orders[city]` -> `dim_city[city]`
- `fact_orders[order_date]` -> `dim_date[date]`
- `fact_orders[order_hour]` -> `dim_hour[hour]`
- `dim_customer[customer_id]` -> `experiment_customer_level[customer_id]`
- `experiment_customer_level[experiment_group]` -> `dim_experiment[experiment_group]`

All fact relationships should be single-to-many with filter direction from dimensions to fact tables unless explicitly using a pre-aggregated measure table.

## Page 1 — Executive Overview

Filters:
- IST date range
- City
- Store
- Experiment group
- Day/night
- Order status

Cards:
- Delivered orders
- Net GMV since launch
- Night order share
- Night repeat rate
- Night/day refund rate
- Experiment relative lift

Visuals:
- Net GMV rank by city
- Night share and night/day average GMV
- Refund rate comparison
- Experiment lift with confidence interval
- Allocation status note

## Page 2 — Night vs Day Economics

Filters:
- IST date range
- City
- Store

Cards:
- Night contribution margin/order
- Day contribution margin/order
- Night store-cost allocation

Visuals:
- Night vs day average GMV
- Night vs day on-time percentage
- Night vs day refund rate
- City night margin ranking
- Night/store cost bridge

## Page 3 — Operational Performance

Filters:
- IST date range
- City
- Store
- Hour
- Day/night
- Status

Visuals:
- Orders by hour
- GMV and refund GMV by hour
- On-time percentage by hour
- Delivery volume calendar/heatmap
- Store performance table
- Cancelled and refund status counts

## Page 4 — Experiment Analysis

Filters:
- City
- Signup cohort
- Experiment group

Visuals:
- Orders per assigned customer by group
- Customers with zero orders retained in population
- Absolute lift with 95% CI
- Relative lift
- Share with at least one night order
- City lift lollipop or dot plot
- Signup-cohort lift dot plot
- Revenue and base contribution margin by group

Show uncertainty and use p-values only as supporting text, not as causal conclusions.

## Interaction rules

- Apply cross-filtering from city/store/date visuals to fact-based pages.
- Do not cross-filter experiment page assignments from order fact filters except by city/signup cohort, because ITT assignment should remain population-based.
- Mark weekend and launch date with `is_since_launch`.
- Use distinct measures for percentage points and percentage lift.
- Never alter refund or negative-GMV values.

## Not reliably calculable

- Exact realized profit: only cost-sheet formulas and allocated fixed night-store costs are available.
- Experiment-arm-specific store-night fixed cost: no arm/store-night allocation exists in the source.
- Refund reason and refund timing: not present.
- Causal margin/lift: no cash margin outcome or instrumented compliance field is available.
- True customer segments beyond city and signup month: limited by available dimensions.
