# Zippto Night Owl — Phase 4: Statistical Experiment Analysis

## Experiment design

The experiment randomizes at the customer level. `experiment_assignment`
contains one row per assigned customer and assigns each customer to
`free_delivery` or `control`. The intent-to-treat analysis includes every
assigned customer, including customers with zero delivered night orders.
Only delivered night orders from 28 September 2026 onward are outcome events.

## Assignment verification

- Assigned customers: 42,000
- Unique assigned customers: 42,000
- Control users: 20,902
- Free-delivery users: 21,098
- Assignment uniqueness: passed
- Assignment/customer one-to-one coverage: passed
- City balance chi-square: 2.406, p=0.4925
- Signup-month balance chi-square: 21.514, p=0.0892

## Primary customer-level result

| Metric | Control | Free delivery |
|---|---:|---:|
| Assigned users | 20,902 | 21,098 |
| Delivered night orders | 13,589 | 15,754 |
| Orders per assigned user | 0.6501 | 0.7467 |
| Customers with at least one night order | 4,426 | 4,542 |
| Share with at least one night order | 21.18% | 21.53% |

The absolute lift in delivered night orders per assigned customer is
**0.0966 orders** (0.7467 -
0.6501). The relative lift is
**14.85%**.

- Welch 95% CI for absolute lift: [0.0670, 0.1262]
- Bootstrap 95% percentile CI: [0.0666, 0.1260]
- Welch p-value: 1.66098e-10
- Permutation p-value: 4.99975e-05

The percentage-point difference in customers with at least one night order is
**0.35 percentage points**, from
21.18% to
21.53%. Its 95% proportion CI is
[-0.0043, 0.0114]
and the uncorrected chi-square p-value is
0.377279.

## Statistical interpretation

The Welch test and permutation test reject equality of customer-level means
at conventional thresholds. The overdispersed count outcome means the Welch
test and percentile bootstrap are descriptive inference tools rather than a
claim of a formal count-model treatment effect. The positive 95% intervals
support an observed increase in orders per assigned user. Percentage lift is
relative, not percentage points.

## Revenue and contribution margin

Night delivered GMV and net revenue use the cost-sheet definitions:
22% of `(GMV - discount)` plus delivery fee, less rider and packaging costs.
Rider cost is matched to the IST order hour.

| Metric | Control | Free delivery |
|---|---:|---:|
| Delivered night GMV | INR 6,448,561.05 | INR 7,491,593.21 |
| GMV per assigned user | INR 308.51 | INR 355.09 |
| Net revenue | INR 1,725,602.99 | INR 1,610,978.58 |
| Net revenue per assigned user | INR 82.56 | INR 76.36 |
| Base contribution margin | INR 842,317.99 | INR 586,968.58 |
| Base margin per assigned user | INR 40.30 | INR 27.82 |

The fixed-cost estimate uses 896 night-enabled store-nights
and totals INR 2,060,800.00. Allocating this shared fixed cost
across all 42,000 assigned users is INR
49.07 per assigned customer.
Including this common allocation, approximate margin per assigned user is
INR -8.77
for control and
INR -21.25
for free delivery.

The apparent absolute margin difference remains
INR -12.48
per assigned customer without assigning a larger fixed-cost share to either
group. This is a descriptive contribution-margin implication, not a
causal profit claim.

## City segment

| segment_type | segment | control_assigned_users | treatment_assigned_users | control_mean_orders | treatment_mean_orders | absolute_lift | relative_lift_pct | welch_ci_low | welch_ci_high | welch_p_value |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| city | Bengaluru | 7119.0000 | 7255.0000 | 0.6646 | 0.7359 | 0.0713 | 10.7359 | 0.0208 | 0.1219 | 0.0057 |
| city | Gurugram | 3798.0000 | 3729.0000 | 0.6280 | 0.7654 | 0.1374 | 21.8788 | 0.0665 | 0.2083 | 0.0001 |
| city | Hyderabad | 3731.0000 | 3727.0000 | 0.6449 | 0.7124 | 0.0675 | 10.4676 | -0.0017 | 0.1367 | 0.0558 |
| city | Mumbai | 6254.0000 | 6387.0000 | 0.6503 | 0.7681 | 0.1178 | 18.1175 | 0.0636 | 0.1720 | 0.0000 |

City heterogeneity Q statistic: 3.498,
df=3, p=0.3210.

## Signup segment

| segment_type | segment | control_assigned_users | treatment_assigned_users | control_mean_orders | treatment_mean_orders | absolute_lift | relative_lift_pct | welch_ci_low | welch_ci_high | welch_p_value |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| signup_cohort | signup_2025_or_before | 9800.0000 | 9648.0000 | 0.6502 | 0.7688 | 0.1186 | 18.2337 | 0.0745 | 0.1626 | 0.0000 |
| signup_cohort | signup_2026 | 11102.0000 | 11450.0000 | 0.6501 | 0.7281 | 0.0781 | 12.0079 | 0.0380 | 0.1181 | 0.0001 |

Signup-cohort heterogeneity Q statistic: 1.780,
df=1, p=0.1822.

## Assumptions and limitations

- Randomization is evaluated before outcome assignment; city and signup-month
  balance tests support—but do not prove—successful randomization.
- Assignment completeness is assumed to represent the actual experiment
  population. No compliance or exposure-to-treatment data is available.
- The analysis uses delivered night orders. Cancelled and refunded records are
  not converted into incremental night-order outcomes.
- The count outcome is overdispersed. Welch/permutation/bootstrap methods are
  reported with this limitation, and no causal claim is made beyond observed
  assignment contrast.
- Multiple city/subgroup comparisons are exploratory and not multiplicity-
  adjusted.
- Fixed night-store cost is shared and spread over all launch-period
  night-enabled store-nights, not measured separately per experiment arm.
- Percentage lift is `(treatment/control - 1) * 100`; it is not a percentage-point difference.

## Output

- Overall customer-level results: `data/processed/analysis_outputs/experiment_results.csv`
- City/signup-segment results: `data/processed/analysis_outputs/experiment_segment_results.csv`

No cleaned dataset, SQL output, or source archive was modified.
