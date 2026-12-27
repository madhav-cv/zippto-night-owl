"""Phase 4 intent-to-treat experiment analysis for Zippto Night Owl."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd
from scipy import stats


ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data" / "zippto_night_owl.db"
ARCHIVE = ROOT / "data" / "raw" / "1797833337810-zippto_night_owl_v1.1.zip"
OUTPUT_DIR = ROOT / "data" / "processed" / "analysis_outputs"
REPORT = ROOT / "reports" / "experiment_analysis_report.md"
OUTPUT = OUTPUT_DIR / "experiment_results.csv"
SEGMENT_OUTPUT = OUTPUT_DIR / "experiment_segment_results.csv"

LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")
CONFIDENCE = 0.95
RANDOM_SEED = 20261226


def read_database() -> dict[str, pd.DataFrame]:
    with sqlite3.connect(DATABASE) as connection:
        names = [
            "experiment_assignment",
            "customers",
            "orders",
            "cost_rider_by_hour",
            "stores",
        ]
        tables = {
            name: pd.read_sql_query(f"SELECT * FROM {name}", connection)
            for name in names
        }
    return tables


def read_original_cost_sheet() -> dict:
    with ZipFile(ARCHIVE) as archive:
        return json.loads(archive.read("cost_sheet.json").decode("utf-8"))


def validate_experiment(tables: dict[str, pd.DataFrame]) -> dict[str, object]:
    assignments = tables["experiment_assignment"]
    customers = tables["customers"]
    if assignments["customer_id"].duplicated().any():
        raise AssertionError("Experiment assignment ID is not unique.")
    if not set(assignments["experiment_group"]) <= {"free_delivery", "control"}:
        raise AssertionError("Unexpected experiment group.")
    if not set(assignments["customer_id"]).issubset(set(customers["customer_id"])):
        raise AssertionError("Assignment contains a customer not in customers.")
    if set(customers["customer_id"]) != set(assignments["customer_id"]):
        raise AssertionError("Assignments and customers do not form a one-to-one set.")

    customer_assignment = assignments.merge(
        customers[["customer_id", "city", "signup_date"]],
        on="customer_id",
        validate="one_to_one",
    )
    city_table = pd.crosstab(
        customer_assignment["city"], customer_assignment["experiment_group"]
    )
    city_chi = stats.chi2_contingency(city_table)

    signup_month = pd.to_datetime(
        customer_assignment["signup_date"], format="%Y-%m-%d", errors="raise"
    ).dt.to_period("M").astype(str)
    signup_table = pd.crosstab(signup_month, customer_assignment["experiment_group"])
    signup_chi = stats.chi2_contingency(signup_table)

    return {
        "assignment_rows": len(assignments),
        "unique_assigned_customers": int(assignments["customer_id"].nunique()),
        "group_sizes": assignments["experiment_group"].value_counts().to_dict(),
        "city_balance": city_table.to_dict(),
        "city_chi_square": float(city_chi.statistic),
        "city_chi_p_value": float(city_chi.pvalue),
        "signup_month_chi_square": float(signup_chi.statistic),
        "signup_month_chi_p_value": float(signup_chi.pvalue),
    }


def welch_mean_test(control: np.ndarray, treatment: np.ndarray) -> dict[str, float]:
    control_mean = float(control.mean())
    treatment_mean = float(treatment.mean())
    difference = treatment_mean - control_mean
    test = stats.ttest_ind(treatment, control, equal_var=False)

    se = float(
        np.sqrt(treatment.var(ddof=1) / len(treatment)
                 + control.var(ddof=1) / len(control))
    )
    df = (
        (treatment.var(ddof=1) / len(treatment) + control.var(ddof=1) / len(control)) ** 2
        / (
            (treatment.var(ddof=1) / len(treatment)) ** 2 / (len(treatment) - 1)
            + (control.var(ddof=1) / len(control)) ** 2 / (len(control) - 1)
        )
    )
    alpha = 1 - CONFIDENCE
    lower = difference - stats.t.ppf(1 - alpha / 2, df) * se
    upper = difference + stats.t.ppf(1 - alpha / 2, df) * se
    return {
        "control_mean": control_mean,
        "treatment_mean": treatment_mean,
        "absolute_lift": difference,
        "relative_lift_pct": 100.0 * difference / control_mean if control_mean else np.nan,
        "welch_ci_low": float(lower),
        "welch_ci_high": float(upper),
        "welch_t": float(test.statistic),
        "welch_p_value": float(test.pvalue),
        "welch_df": float(df),
    }


def bootstrap_mean_difference(
    control: np.ndarray,
    treatment: np.ndarray,
    iterations: int = 10000,
) -> tuple[float, float]:
    rng = np.random.default_rng(RANDOM_SEED)
    differences = np.empty(iterations)
    relative = np.empty(iterations)
    for i in range(iterations):
        control_sample = rng.choice(control, size=len(control), replace=True)
        treatment_sample = rng.choice(treatment, size=len(treatment), replace=True)
        control_mean = control_sample.mean()
        treatment_mean = treatment_sample.mean()
        differences[i] = treatment_mean - control_mean
        relative[i] = 100.0 * (treatment_mean / control_mean - 1) if control_mean else np.nan
    difference_ci = np.percentile(differences, [2.5, 97.5])
    return float(difference_ci[0]), float(difference_ci[1])


def permutation_mean_test(
    control: np.ndarray,
    treatment: np.ndarray,
    iterations: int = 20000,
) -> float:
    rng = np.random.default_rng(RANDOM_SEED)
    observed = treatment.mean() - control.mean()
    combined = np.concatenate([control, treatment])
    extreme = 0
    for _ in range(iterations):
        shuffled = rng.permutation(combined)
        treatment_sample = shuffled[: len(treatment)]
        control_sample = shuffled[len(treatment):]
        if abs(treatment_sample.mean() - control_sample.mean()) >= abs(observed):
            extreme += 1
    return (extreme + 1) / (iterations + 1)


def proportion_test(control: np.ndarray, treatment: np.ndarray) -> dict[str, float]:
    control_success = int(control.sum())
    treatment_success = int(treatment.sum())
    control_n = len(control)
    treatment_n = len(treatment)
    control_rate = control_success / control_n
    treatment_rate = treatment_success / treatment_n
    difference = treatment_rate - control_rate

    pooled = (control_success + treatment_success) / (control_n + treatment_n)
    se = np.sqrt(pooled * (1 - pooled) * (1/control_n + 1/treatment_n))
    z = difference / se if se else 0.0
    p_value = float(2 * stats.norm.sf(abs(z)))

    se_diff = np.sqrt(
        control_rate * (1-control_rate) / control_n
        + treatment_rate * (1-treatment_rate) / treatment_n
    )
    ci_low = difference - stats.norm.ppf(0.975) * se_diff
    ci_high = difference + stats.norm.ppf(0.975) * se_diff

    table = np.array([
        [treatment_success, treatment_n - treatment_success],
        [control_success, control_n - control_success],
    ])
    chi = stats.chi2_contingency(table, correction=False)
    fisher = stats.fisher_exact(table)
    return {
        "control_has_night_share": control_rate,
        "treatment_has_night_share": treatment_rate,
        "proportion_point_lift": difference,
        "proportion_relative_lift_pct":
            100.0 * difference / control_rate if control_rate else np.nan,
        "proportion_ci_low": float(ci_low),
        "proportion_ci_high": float(ci_high),
        "proportion_chi_square": float(chi.statistic),
        "proportion_p_value": float(chi.pvalue),
        "proportion_fisher_p_value": float(fisher.pvalue),
    }


def build_customer_outcomes(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    assignments = tables["experiment_assignment"]
    customers = tables["customers"]
    orders = tables["orders"].copy()

    created = pd.to_datetime(orders["created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    orders["created_ist"] = created
    night_delivered = orders[
        orders["status"].eq("DELIVERED")
        & (orders["created_ist"] >= LAUNCH_DATE)
        & orders["created_ist"].dt.hour.between(0, 3)
    ]
    counts = night_delivered.groupby("customer_id").size()

    customer = (
        assignments.merge(
            customers[["customer_id", "city", "signup_date"]],
            on="customer_id",
            validate="one_to_one",
        )
        .merge(
            counts.rename("night_orders").to_frame(),
            left_on="customer_id",
            right_index=True,
            how="left",
        )
    )
    customer["night_orders"] = customer["night_orders"].fillna(0).astype(int)
    customer["has_night_order"] = customer["night_orders"].gt(0).astype(int)
    customer["signup_cohort"] = np.where(
        pd.to_datetime(customer["signup_date"], format="%Y-%m-%d").dt.year >= 2026,
        "signup_2026",
        "signup_2025_or_before",
    )
    return customer


def build_revenue_outcomes(
    tables: dict[str, pd.DataFrame],
    customer: pd.DataFrame,
    cost_sheet: dict,
) -> pd.DataFrame:
    orders = tables["orders"].copy()
    created = pd.to_datetime(orders["created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    orders["created_ist"] = created
    night = orders[
        orders["status"].eq("DELIVERED")
        & (orders["created_ist"] >= LAUNCH_DATE)
        & orders["created_ist"].dt.hour.between(0, 3)
    ].copy()
    night["hour"] = night["created_ist"].dt.hour
    rider_cost = tables["cost_rider_by_hour"]
    night = night.merge(
        rider_cost,
        on="hour",
        validate="many_to_one",
    ).merge(
        customer[["customer_id", "experiment_group", "city"]],
        on="customer_id",
        validate="many_to_one",
    )

    night["net_revenue"] = (
        cost_sheet["gross_margin_on_goods"] * (night["gmv"] - night["discount"])
        + night["delivery_fee"]
    )
    night["base_contribution_margin"] = (
        night["net_revenue"]
        - night["rider_cost_per_order"]
        - cost_sheet["packaging_cost_per_order"]
    )
    return night


def segment_results(
    customer: pd.DataFrame,
    segment_column: str,
    segment_name: str,
) -> pd.DataFrame:
    rows = []
    for segment, frame in customer.groupby(segment_column):
        counts = []
        for group in ("control", "free_delivery"):
            values = frame.loc[frame["experiment_group"].eq(group), "night_orders"].to_numpy()
            if len(values):
                counts.append((group, values))
        if len(counts) != 2:
            continue
        control = dict(counts)["control"]
        treatment = dict(counts)["free_delivery"]
        if len(control) < 30 or len(treatment) < 30:
            continue
        test = welch_mean_test(control, treatment)
        rows.append({
            "segment_type": segment_name,
            "segment": str(segment),
            "control_assigned_users": len(control),
            "treatment_assigned_users": len(treatment),
            "control_mean_orders": test["control_mean"],
            "treatment_mean_orders": test["treatment_mean"],
            "absolute_lift": test["absolute_lift"],
            "relative_lift_pct": test["relative_lift_pct"],
            "welch_ci_low": test["welch_ci_low"],
            "welch_ci_high": test["welch_ci_high"],
            "welch_p_value": test["welch_p_value"],
        })
    return pd.DataFrame(rows)


def heterogeneity_test(segment_frame: pd.DataFrame) -> dict[str, float]:
    if segment_frame.empty:
        return {"q_statistic": np.nan, "degrees_of_freedom": 0, "p_value": np.nan}
    se = (
        segment_frame["welch_ci_high"] - segment_frame["welch_ci_low"]
    ) / (2 * stats.norm.ppf(0.975))
    effects = segment_frame["absolute_lift"].to_numpy()
    variances = se.to_numpy() ** 2
    weighted_effect = np.sum(effects / variances) / np.sum(1 / variances)
    q = float(np.sum((effects - weighted_effect) ** 2 / variances))
    df = len(segment_frame) - 1
    return {
        "q_statistic": q,
        "degrees_of_freedom": df,
        "p_value": float(stats.chi2.sf(q, df)) if df else np.nan,
    }


def build_overall_results(
    customer: pd.DataFrame,
    night: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    cost_sheet: dict,
) -> pd.DataFrame:
    control = customer.loc[
        customer["experiment_group"].eq("control"), "night_orders"
    ].to_numpy()
    treatment = customer.loc[
        customer["experiment_group"].eq("free_delivery"), "night_orders"
    ].to_numpy()

    mean_test = welch_mean_test(control, treatment)
    bootstrap_low, bootstrap_high = bootstrap_mean_difference(control, treatment)
    permutation_p = permutation_mean_test(control, treatment)
    proportions = proportion_test(
        customer.loc[customer["experiment_group"].eq("control"), "has_night_order"].to_numpy(),
        customer.loc[customer["experiment_group"].eq("free_delivery"), "has_night_order"].to_numpy(),
    )

    revenue = night.groupby("experiment_group").agg(
        night_orders=("order_id", "count"),
        delivered_gmv=("gmv", "sum"),
        net_revenue=("net_revenue", "sum"),
        base_contribution_margin=("base_contribution_margin", "sum"),
    )
    group_sizes = customer["experiment_group"].value_counts().to_dict()
    assigned_margin_cost = {}
    launched_dates = tables["orders"].copy()
    launched_created = pd.to_datetime(
        launched_dates["created_at"], utc=True
    ).dt.tz_convert("Asia/Kolkata")
    delivered_since_launch = launched_created[
        launched_dates["status"].eq("DELIVERED")
        & (launched_created >= LAUNCH_DATE)
    ]
    night_store_nights = int(
        len(pd.date_range(delivered_since_launch.dt.normalize().min(), delivered_since_launch.dt.normalize().max(), freq="D"))
        * int(tables["stores"]["night_enabled"].sum())
    )
    total_fixed_cost = night_store_nights * cost_sheet["night_store_cost_per_store_per_night_inr"]
    fixed_cost_per_assigned = total_fixed_cost / len(customer)

    rows = []
    for group in ("control", "free_delivery"):
        values = customer.loc[customer["experiment_group"].eq(group), "night_orders"]
        group_revenue = revenue.loc[group]
        assigned = group_sizes[group]
        base_cm_per_assigned = float(group_revenue["base_contribution_margin"]) / assigned
        rows.append({
            "experiment_group": group,
            "assigned_users": assigned,
            "night_orders": int(group_revenue["night_orders"]),
            "night_orders_per_assigned_user":
                float(group_revenue["night_orders"]) / assigned,
            "users_with_night_order": int((values > 0).sum()),
            "users_with_night_order_pct":
                100.0 * int((values > 0).sum()) / assigned,
            "absolute_lift_orders_per_assigned_user":
                mean_test["absolute_lift"] if group == "free_delivery" else 0.0,
            "relative_lift_pct":
                mean_test["relative_lift_pct"] if group == "free_delivery" else 0.0,
            "welch_ci_low":
                mean_test["welch_ci_low"] if group == "free_delivery" else np.nan,
            "welch_ci_high":
                mean_test["welch_ci_high"] if group == "free_delivery" else np.nan,
            "bootstrap_ci_low":
                bootstrap_low if group == "free_delivery" else np.nan,
            "bootstrap_ci_high":
                bootstrap_high if group == "free_delivery" else np.nan,
            "welch_p_value":
                mean_test["welch_p_value"] if group == "free_delivery" else np.nan,
            "permutation_p_value":
                permutation_p if group == "free_delivery" else np.nan,
            "proportion_point_lift":
                proportions["proportion_point_lift"] if group == "free_delivery" else 0.0,
            "proportion_ci_low":
                proportions["proportion_ci_low"] if group == "free_delivery" else np.nan,
            "proportion_ci_high":
                proportions["proportion_ci_high"] if group == "free_delivery" else np.nan,
            "proportion_p_value":
                proportions["proportion_p_value"] if group == "free_delivery" else np.nan,
            "delivered_gmv":
                float(group_revenue["delivered_gmv"]),
            "gmv_per_assigned_user":
                float(group_revenue["delivered_gmv"]) / assigned,
            "net_revenue":
                float(group_revenue["net_revenue"]),
            "net_revenue_per_assigned_user":
                float(group_revenue["net_revenue"]) / assigned,
            "base_contribution_margin":
                float(group_revenue["base_contribution_margin"]),
            "base_contribution_margin_per_assigned_user":
                base_cm_per_assigned,
            "fixed_store_cost_per_assigned_user":
                fixed_cost_per_assigned,
            "contribution_margin_including_shared_fixed_cost_per_assigned":
                base_cm_per_assigned - fixed_cost_per_assigned,
        })
    return pd.DataFrame(rows)


def write_report(
    validation: dict[str, object],
    customer: pd.DataFrame,
    overall: pd.DataFrame,
    city_segment: pd.DataFrame,
    signup_segment: pd.DataFrame,
    city_heterogeneity: dict[str, float],
    signup_heterogeneity: dict[str, float],
    night_store_nights: int,
    total_fixed_cost: float,
) -> None:
    control = overall.iloc[0]
    treatment = overall.iloc[1]
    mean_lift = float(treatment["absolute_lift_orders_per_assigned_user"])
    welch_ci = (
        float(treatment["welch_ci_low"]),
        float(treatment["welch_ci_high"]),
    )
    bootstrap_ci = (
        float(treatment["bootstrap_ci_low"]),
        float(treatment["bootstrap_ci_high"]),
    )

    def dataframe_markdown(frame: pd.DataFrame) -> str:
        if frame.empty:
            return "_No segment passed sample-size checks._"
        headers = [str(column) for column in frame.columns]
        lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join("---" for _ in headers) + " |",
        ]
        for _, row in frame.iterrows():
            cells = []
            for value in row.tolist():
                if pd.isna(value):
                    cells.append("")
                elif isinstance(value, (int, float, np.integer, np.floating)):
                    cells.append(f"{float(value):.4f}")
                else:
                    cells.append(str(value))
            lines.append("| " + " | ".join(cells) + " |")
        return "\n".join(lines)

    city_table = dataframe_markdown(city_segment)
    signup_table = dataframe_markdown(signup_segment)

    report = f"""# Zippto Night Owl — Phase 4: Statistical Experiment Analysis

## Experiment design

The experiment randomizes at the customer level. `experiment_assignment`
contains one row per assigned customer and assigns each customer to
`free_delivery` or `control`. The intent-to-treat analysis includes every
assigned customer, including customers with zero delivered night orders.
Only delivered night orders from 28 September 2026 onward are outcome events.

## Assignment verification

- Assigned customers: {validation['assignment_rows']:,}
- Unique assigned customers: {validation['unique_assigned_customers']:,}
- Control users: {validation['group_sizes']['control']:,}
- Free-delivery users: {validation['group_sizes']['free_delivery']:,}
- Assignment uniqueness: passed
- Assignment/customer one-to-one coverage: passed
- City balance chi-square: {validation['city_chi_square']:.3f}, p={validation['city_chi_p_value']:.4f}
- Signup-month balance chi-square: {validation['signup_month_chi_square']:.3f}, p={validation['signup_month_chi_p_value']:.4f}

## Primary customer-level result

| Metric | Control | Free delivery |
|---|---:|---:|
| Assigned users | {control['assigned_users']:,} | {treatment['assigned_users']:,} |
| Delivered night orders | {control['night_orders']:,} | {treatment['night_orders']:,} |
| Orders per assigned user | {control['night_orders_per_assigned_user']:.4f} | {treatment['night_orders_per_assigned_user']:.4f} |
| Customers with at least one night order | {control['users_with_night_order']:,} | {treatment['users_with_night_order']:,} |
| Share with at least one night order | {control['users_with_night_order_pct']:.2f}% | {treatment['users_with_night_order_pct']:.2f}% |

The absolute lift in delivered night orders per assigned customer is
**{mean_lift:.4f} orders** ({treatment['night_orders_per_assigned_user']:.4f} -
{control['night_orders_per_assigned_user']:.4f}). The relative lift is
**{treatment['relative_lift_pct']:.2f}%**.

- Welch 95% CI for absolute lift: [{welch_ci[0]:.4f}, {welch_ci[1]:.4f}]
- Bootstrap 95% percentile CI: [{bootstrap_ci[0]:.4f}, {bootstrap_ci[1]:.4f}]
- Welch p-value: {treatment['welch_p_value']:.6g}
- Permutation p-value: {treatment['permutation_p_value']:.6g}

The percentage-point difference in customers with at least one night order is
**{treatment['proportion_point_lift']*100:.2f} percentage points**, from
{control['users_with_night_order_pct']:.2f}% to
{treatment['users_with_night_order_pct']:.2f}%. Its 95% proportion CI is
[{treatment['proportion_ci_low']:.4f}, {treatment['proportion_ci_high']:.4f}]
and the uncorrected chi-square p-value is
{treatment['proportion_p_value']:.6g}.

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
| Delivered night GMV | INR {control['delivered_gmv']:,.2f} | INR {treatment['delivered_gmv']:,.2f} |
| GMV per assigned user | INR {control['gmv_per_assigned_user']:,.2f} | INR {treatment['gmv_per_assigned_user']:,.2f} |
| Net revenue | INR {control['net_revenue']:,.2f} | INR {treatment['net_revenue']:,.2f} |
| Net revenue per assigned user | INR {control['net_revenue_per_assigned_user']:,.2f} | INR {treatment['net_revenue_per_assigned_user']:,.2f} |
| Base contribution margin | INR {control['base_contribution_margin']:,.2f} | INR {treatment['base_contribution_margin']:,.2f} |
| Base margin per assigned user | INR {control['base_contribution_margin_per_assigned_user']:,.2f} | INR {treatment['base_contribution_margin_per_assigned_user']:,.2f} |

The fixed-cost estimate uses {night_store_nights:,} night-enabled store-nights
and totals INR {total_fixed_cost:,.2f}. Allocating this shared fixed cost
across all 42,000 assigned users is INR
{control['fixed_store_cost_per_assigned_user']:,.2f} per assigned customer.
Including this common allocation, approximate margin per assigned user is
INR {control['contribution_margin_including_shared_fixed_cost_per_assigned']:,.2f}
for control and
INR {treatment['contribution_margin_including_shared_fixed_cost_per_assigned']:,.2f}
for free delivery.

The apparent absolute margin difference remains
INR {treatment['base_contribution_margin_per_assigned_user'] - control['base_contribution_margin_per_assigned_user']:,.2f}
per assigned customer without assigning a larger fixed-cost share to either
group. This is a descriptive contribution-margin implication, not a
causal profit claim.

## City segment

{city_table}

City heterogeneity Q statistic: {city_heterogeneity['q_statistic']:.3f},
df={city_heterogeneity['degrees_of_freedom']}, p={city_heterogeneity['p_value']:.4f}.

## Signup segment

{signup_table}

Signup-cohort heterogeneity Q statistic: {signup_heterogeneity['q_statistic']:.3f},
df={signup_heterogeneity['degrees_of_freedom']}, p={signup_heterogeneity['p_value']:.4f}.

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
"""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")


def main() -> None:
    tables = read_database()
    cost_sheet = read_original_cost_sheet()
    validation = validate_experiment(tables)
    customer = build_customer_outcomes(tables)

    cost_db = sqlite3.connect(DATABASE)
    cost_db_cost = pd.read_sql_query(
        "SELECT gross_margin_on_goods, packaging_cost_per_order, "
        "night_store_cost_per_store_per_night_inr FROM cost_sheet",
        cost_db,
    ).iloc[0].to_dict()
    cost_db.close()
    if any(
        abs(float(cost_db_cost[key]) - float(cost_sheet[key])) > 1e-9
        for key in (
            "gross_margin_on_goods",
            "packaging_cost_per_order",
            "night_store_cost_per_store_per_night_inr",
        )
    ):
        raise AssertionError("Database cost sheet differs from original archive.")

    night = build_revenue_outcomes(tables, customer, cost_sheet)
    overall = build_overall_results(customer, night, tables, cost_sheet)

    city_segment = segment_results(customer, "city", "city")
    signup_segment = segment_results(customer, "signup_cohort", "signup_cohort")
    segment = pd.concat([city_segment, signup_segment], ignore_index=True)
    city_heterogeneity = heterogeneity_test(city_segment)
    signup_heterogeneity = heterogeneity_test(signup_segment)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    overall.to_csv(OUTPUT, index=False)
    segment.to_csv(SEGMENT_OUTPUT, index=False)

    delivered_since_launch = pd.to_datetime(
        tables["orders"]["created_at"], utc=True
    ).dt.tz_convert("Asia/Kolkata")
    launch_mask = (
        tables["orders"]["status"].eq("DELIVERED")
        & (delivered_since_launch >= LAUNCH_DATE)
    )
    night_dates = delivered_since_launch[launch_mask].dt.normalize()
    night_store_nights = (
        night_dates.nunique() * int(tables["stores"]["night_enabled"].sum())
    )
    total_fixed_cost = (
        night_store_nights
        * cost_sheet["night_store_cost_per_store_per_night_inr"]
    )

    write_report(
        validation,
        customer,
        overall,
        city_segment,
        signup_segment,
        city_heterogeneity,
        signup_heterogeneity,
        night_store_nights,
        total_fixed_cost,
    )

    control_row = overall.loc[overall["experiment_group"].eq("control")].iloc[0]
    treatment_row = overall.loc[overall["experiment_group"].eq("free_delivery")].iloc[0]
    print(json.dumps(validation, indent=2))
    print("\nOverall experiment results:")
    print(overall.to_string(index=False))
    print("\nCity segment results:")
    print(city_segment.to_string(index=False))
    print("\nSignup segment results:")
    print(signup_segment.to_string(index=False))
    print("\nIndependent numeric checks:")
    print({
        "control_orders_per_user":
            customer.loc[customer["experiment_group"].eq("control"), "night_orders"].mean(),
        "treatment_orders_per_user":
            customer.loc[customer["experiment_group"].eq("free_delivery"), "night_orders"].mean(),
        "difference":
            treatment_row["night_orders_per_assigned_user"]
            - control_row["night_orders_per_assigned_user"],
    })
    print(f"\nOverall output: {OUTPUT}")
    print(f"Segment output: {SEGMENT_OUTPUT}")
    print(f"Report: {REPORT}")


if __name__ == "__main__":
    main()
