# Zippto Night Owl — Phase 2: Data Cleaning and Validation

## Source and reproducibility

The source archive was loaded directly from `data/raw/`; no raw file was
extracted, changed, or overwritten. The cleaning code is in
`src/data_cleaning.py` and the executed workflow is in
`notebooks/02_data_cleaning.ipynb`. Output tables are written to
`data/processed/`.

## Row-count audit

Counts below are for the order table. Row-preserving transformations are shown
with equal before/after counts.

| Operation | Rows before | Rows after | Rows removed |
|---|---:|---:|---:|
| Loaded raw orders from archive | 0 | 340,249 | 0 |
| Removed exact duplicate order rows | 340,249 | 339,116 | 1,133 |
| Standardized city values from store/rider dimensions | 339,116 | 339,116 | 0 |
| Converted created_at values to timezone-aware IST | 339,116 | 339,116 | 0 |
| Collapsed verified duplicate transactions | 339,116 | 336,547 | 2,569 |
| Removed rows marked is_test=True | 336,547 | 335,647 | 900 |

Dataset row counts:

| Dataset | Raw rows | Processed rows |
|---|---:|---:|
| `cost_rider_by_hour.csv` | 24 | 24 |
| `customers.csv` | 42,000 | 42,000 |
| `experiment_assignment.csv` | 42,000 | 42,000 |
| `orders.csv` | 340,249 | 335,647 |
| `riders.csv` | 240 | 240 |
| `stores.csv` | 28 | 28 |

## Duplicate investigation and removal logic

The raw table had 340,249 rows, including
1,133 exact duplicate rows
(DELIVERED: 1,053, REFUNDED: 42, CANCELLED: 38). Exact full-row duplicates were identified and removed first,
retaining the first source occurrence.

Repeated `order_id` groups were evaluated separately. A duplicate transaction
was removed only when all transaction columns matched after city
standardization and timestamp conversion, excluding `source_system` because it
records ingestion origin rather than transaction identity. A stable
representative was selected (`app` before `legacy_pos`, then original row
order). Any repeated ID with differing transaction attributes would be kept
and reported, not blindly dropped. This removed
2,569 verified repeat rows from
3,702 raw repeated-ID groups. The processed
table has 0 rows in repeated
ID groups; no conflicting transaction signatures were found.

## City standardization

Order-city aliases were mapped from each order's store ID to the canonical city
in `stores.csv`; rider city had to agree for every order. The following
observed aliases were validated:

| Observed normalized city | Canonical dimension city |
|---|---|
| `bangalore` | Bengaluru |
| `bengaluru` | Bengaluru |
| `blr` | Bengaluru |
| `bombay` | Mumbai |
| `gurgaon` | Gurugram |
| `gurugram` | Gurugram |
| `hyd` | Hyderabad |
| `hyderabad` | Hyderabad |
| `mumbai` | Mumbai |

All city-bearing CSV tables were checked against these validated canonical
values. Order cities now match the referenced store and rider city.

## Timestamp conversion

`legacy_pos` timestamps were parsed using their explicit `Z` UTC marker and
converted to `Asia/Kolkata`. Naive `app` timestamps were parsed as local IST,
consistent with all 1,547 cross-source duplicate pairs in Phase 1, where the
instants match exactly under that interpretation. Processed `created_at`
timestamps carry the `+05:30` offset. Source timestamp strings remain
unmodified in the ZIP.

## Test orders, refunds, and missing values

Rows with `is_test=True` were removed after duplicate handling:
900 rows. This uses the explicit indicator rather
than inferring test status from customer IDs or other fields.

Refund transactions were retained. The raw archive had
10,128 refund rows and
10,005 distinct refund IDs; the processed table has
10,005 rows representing those
10,005 distinct refund IDs. Every
processed refund has negative GMV. Repeated/exact duplicate representations
of a refund ID were collapsed only when their normalized transaction
attributes matched; unique refund IDs and their negative GMV values were
preserved.

Remaining order missing values: `promo_code`: 277,075, `delivered_minutes`: 18,666. Missing promo codes were
left null. Missing delivery times remain on cancelled/refunded records; there
are 0 delivered rows
missing delivery minutes. No missing values were imputed.

Missing order values by status:
{
  "CANCELLED": {
    "promo_code": 7079,
    "delivered_minutes": 8661
  },
  "DELIVERED": {
    "promo_code": 259991
  },
  "REFUNDED": {
    "promo_code": 10005,
    "delivered_minutes": 10005
  }
}

Missing values across all processed CSV datasets:
- `cost_rider_by_hour`: none
- `customers`: none
- `experiment_assignment`: none
- `orders`: {"promo_code": 277075, "delivered_minutes": 18666}
- `riders`: none
- `stores`: none

Processed order rows by status: DELIVERED: 316,981, REFUNDED: 10,005, CANCELLED: 8,661.

## Validation results

- Exact duplicate order rows remaining: 0
- Rows in repeated order-ID groups remaining: 0
- Test rows remaining: 0
- Unmatched order references: {"customer_id": 0, "store_id": 0, "rider_id": 0}
- Rows with unknown statuses: 0
- Required order rows with missing fields: 0
- Rows with invalid required numeric values: 0
- Non-refund rows with negative GMV: 0
- Refund ID set and each refund GMV value preserved: passed
- All timestamps represented in IST: passed
- Order city matches referenced canonical store/rider city: passed

The pipeline raises an error if required dimensions are missing, city aliases
are ambiguous, timestamps do not match the observed formats, or the validation
checks above fail. Conflicting repeated IDs are retained rather than silently
discarded.

## Phase boundary

This phase prepares validated processed datasets only. It does not answer any
of the 12 business questions or calculate night/day business metrics.
