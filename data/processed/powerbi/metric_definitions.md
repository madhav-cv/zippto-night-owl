# Zippto Night Owl — Metric Definitions

## Shared definitions

- **Night:** IST hour 00:00–03:59, inclusive.
- **Day:** every IST hour not in 00:00–03:59.
- **Since launch:** order date on or after 28 September 2026.
- **Cleaned data:** test orders, exact/verified duplicate transactions and city variants were handled in Phase 2.
- **Refund:** a cleaned row with `status = REFUNDED` and negative `gmv`.
- **Cancelled:** excluded from delivered/GMV/experience order metrics unless explicitly shown.

## Core formulas

| Metric | Formula |
|---|---|
| Delivered GMV | `SUM(gmv) WHERE status = DELIVERED` |
| Refunded GMV | `ABS(SUM(gmv) WHERE status = REFUNDED)` for display |
| Net GMV | `SUM(gmv) for DELIVERED and REFUNDED` |
| Average GMV | `SUM(gmv) / COUNT(delivered rows)` |
| Night order share | `Night delivered orders / Delivered orders since launch * 100` |
| On-time percentage | `COUNT(delivered_minutes <= promised_minutes) / COUNT(delivered rows with both values) * 100` |
| Refund rate | `Absolute refunded GMV / Delivered GMV * 100` |
| Night repeat rate | `Customers with 2+ delivered night orders since launch / Customers with 1+ delivered night order since launch * 100` |
| Absolute experiment lift | `Free-delivery orders per assigned user - Control orders per assigned user` |
| Relative experiment lift | `(Free-delivery orders per assigned user / Control orders per assigned user - 1) * 100` |
| Percentage-point lift | `Treatment share - Control share` |

## Contribution margin

Net revenue uses the original cost-sheet formula:

`0.22 * (GMV - Discount) + Delivery Fee`

For a delivered order:

`Base contribution margin = Net revenue - Rider cost - INR 7 packaging`

Rider cost is matched to the IST order hour.

Night-store cost is:

`Number of night-enabled stores * Number of launch store-nights * INR 2,300`

It is spread over delivered night orders for the corresponding overall or city-level denominator.

## Known limitations

- No reliable group-specific fixed night-store allocation can be inferred because the experiment does not have an observed experiment-arm store-night assignment.
- Net GMV uses delivered GMV plus negative refund GMV; it is not a cash-received or gross profit metric.
- Cancelled, refunded and delivered rows remain distinguishable; cancelled GMV is excluded from delivered GMV and net GMV.
- Missing `promo_code` and status-appropriate delivery minutes are not imputed.
- City margin uses observed delivered order costs plus the documented store-night allocation assumption.
- Experiment customer segment results are exploratory and sample-size guarded.
