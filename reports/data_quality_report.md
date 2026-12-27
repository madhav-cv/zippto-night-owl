# Zippto Night Owl — Phase 1: Dataset Exploration

## Scope and method

This report covers Phase 1 only. The raw directory contains one source file,
`data/raw/1797833337810-zippto_night_owl_v1.1.zip`; the CSVs, JSON, README, and
questions were read directly from the ZIP without extraction or modification.
The README describes 16 weeks of order data and mixed UTC/IST timestamps. The
questions define night as 00:00–04:00 IST and launch as 28 September 2026, but
neither definition is applied in this exploration.

No rows were cleaned, filtered, or removed. Refund records and repeated order
IDs are retained and investigated below. Counts and inferred dtypes are from
the supplied files as loaded by pandas.

## Dataset inventory

| Dataset | Rows | Columns | Missing cells | Exact duplicate rows |
|---|---:|---:|---:|---:|
| `cost_rider_by_hour.csv` | 24 | 2 | 0 | 0 |
| `customers.csv` | 42,000 | 3 | 0 | 0 |
| `experiment_assignment.csv` | 42,000 | 3 | 0 | 0 |
| `orders.csv` | 340,249 | 15 | 299,820 | 1,133 |
| `riders.csv` | 240 | 2 | 0 | 0 |
| `stores.csv` | 28 | 3 | 0 | 0 |
| `cost_sheet.json` | 4 top-level keys | — | — | — |

### CSV columns and dtypes

- **`cost_rider_by_hour.csv`** — `hour` (`int64`), `rider_cost_per_order`
  (`float64`).
- **`customers.csv`** — `customer_id` (`str`), `city` (`str`), `signup_date`
  (`str`).
- **`experiment_assignment.csv`** — `customer_id` (`str`),
  `experiment_group` (`str`), `assigned_at` (`str`).
- **`orders.csv`** — `order_id` (`str`), `customer_id` (`str`), `store_id`
  (`str`), `rider_id` (`str`), `city` (`str`), `created_at` (`str`),
  `source_system` (`str`), `status` (`str`), `gmv` (`float64`), `discount`
  (`float64`), `delivery_fee` (`float64`), `promo_code` (`str`),
  `promised_minutes` (`int64`), `delivered_minutes` (`float64`), `is_test`
  (`bool`).
- **`riders.csv`** — `rider_id` (`str`), `city` (`str`).
- **`stores.csv`** — `store_id` (`str`), `city` (`str`), `night_enabled`
  (`bool`).

`cost_sheet.json` contains `gross_margin_on_goods` (`float`),
`packaging_cost_per_order` (`float`), `night_store_cost_per_store_per_night_inr`
(`float`), and `notes` (`str`). Its notes specify the revenue and night-store
cost definitions for later analysis. The rider-cost CSV has one row per hour
from 0 through 23.

## Missing values

Only `orders.csv` has missing cells:

| Column | Missing | Notes from observed status counts |
|---|---:|---|
| `promo_code` | 280,899 | 263,588 delivered, 10,128 refunded, 7,183 cancelled |
| `delivered_minutes` | 18,921 | 8,793 cancelled and 10,128 refunded; delivered rows have values |

All columns in the other CSVs have zero missing values.

## Duplicate records and order IDs

- `orders.csv` has **1,133 exact duplicate rows** (duplicate rows beyond each
  first occurrence). No exact duplicate rows were found in the other CSVs.
- There are **3,702 repeated `order_id` groups**, each containing exactly two
  rows (3,702 additional rows total).
- Of these groups, 1,133 have identical full records and 2,569 have differing
  row contents. Differences are found in `city` (1,794 groups), `created_at`
  (1,547), and `source_system` (1,547); these counts can overlap. No repeated
  ID group has different statuses.
- No duplicate IDs were removed. Repeated IDs should be resolved only after
  establishing the intended record/transaction grain.

## City spelling consistency

The 13 raw `orders.csv` city values correspond to four canonical city names in
the store and rider dimensions:

| Raw order city | Rows | Dimension city |
|---|---:|---|
| `Bengaluru` | 80,300 | Bengaluru |
| `Mumbai` | 72,839 | Mumbai |
| `Gurugram` | 42,640 | Gurugram |
| `Hyderabad` | 42,111 | Hyderabad |
| `Bombay` | 15,687 | Mumbai |
| `mumbai` | 15,577 | Mumbai |
| `bengaluru ` | 11,624 | Bengaluru |
| `Bangalore` | 11,578 | Bengaluru |
| `BLR` | 11,501 | Bengaluru |
| `Gurgaon` | 9,228 | Gurugram |
| `gurugram` | 9,088 | Gurugram |
| `hyderabad ` | 9,041 | Hyderabad |
| `Hyd` | 9,035 | Hyderabad |

Order city differs from the referenced store and rider city on **102,359 rows**
for each dimension. These mismatches are the nine non-canonical spellings
listed above. Customer-city comparisons also show 102,084 mismatches among
matched customer rows; 917 test rows have no customer dimension row.

## Timestamp formats

All 340,249 `created_at` values match one of two observed formats, and their
format is completely associated with `source_system`:

| Source system | Format | Rows |
|---|---|---:|
| `app` | `YYYY-MM-DD HH:MM:SS` (no timezone marker) | 238,025 |
| `legacy_pos` | `YYYY-MM-DDTHH:MM:SSZ` (Z-suffixed UTC) | 102,224 |

The `app` strings have no explicit timezone marker. As a check, the 1,547
repeated IDs that have both an `app` and a `legacy_pos` row all represent the
same instant when the naive `app` time is interpreted as IST and the
`legacy_pos` `Z` time as UTC. This supports reading the `app` format as local
IST and the `legacy_pos` format as UTC, though only the latter is explicitly
marked in the source. No source timestamps were rewritten.

## Refund and test-order records

| Status | Rows | Unique row IDs | Test rows | Negative-GMV rows |
|---|---:|---:|---:|---:|
| `DELIVERED` | 321,328 | 317,851 | 886 | 0 |
| `REFUNDED` | 10,128 | 10,005 | 0 | 10,128 |
| `CANCELLED` | 8,793 | 8,691 | 31 | 0 |

- All refund rows have negative `gmv`; their `gmv` sum is **-3,414,789.14**.
- Refund IDs use a trailing `-R`. Removing that suffix for comparison (without
  changing source IDs) links all 10,128 refund rows to delivered order IDs;
  none link to a cancelled order ID. The refund rows contain 10,005 distinct
  base order IDs.
- There are 123 repeated refund row-ID groups and 42 exact duplicate refund
  rows. Refund rows are retained.
- There are 917 test rows: 886 delivered and 31 cancelled, spanning 900 unique
  order IDs. All use customer ID `C_TEST_QA`, which is absent from
  `customers.csv`; no refund row is marked as a test.

## Relationships across datasets

- The 42,000 customer IDs match the 42,000 experiment-assignment IDs one-to-one;
  neither table has duplicate keys or unmatched IDs. Assignment groups contain
  21,098 `free_delivery` and 20,902 `control` users.
- All order `store_id` and `rider_id` values match unique dimension keys.
- 917 order rows have no matching customer key, all for the single test ID
  `C_TEST_QA`. There are 1,598 customer dimension IDs with no order rows.
- The customer, store, and rider dimension city values use the same four
  canonical city names. There are seven stores and 60 riders per city.

## Phase 1 conclusion

The observed issues to carry forward for a separately approved cleaning phase
are repeated order IDs (including exact and differing row pairs), nine
non-canonical order-city spellings, mixed timestamp representations, 917
synthetic test rows with no customer dimension record, and missing optional or
status-dependent order fields. Refunds are identifiable as negative rows with
`-R` IDs linked to delivered IDs, and must remain represented in later work.
No data cleaning or business-question analysis was performed.
