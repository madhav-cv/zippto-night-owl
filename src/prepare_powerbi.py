"""Prepare Power BI-ready exports without modifying cleaned or SQL sources."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
DATABASE = ROOT / "data" / "zippto_night_owl.db"
PROCESSED = ROOT / "data" / "processed"
ANALYSIS = PROCESSED / "analysis_outputs"
OUTPUT = PROCESSED / "powerbi"
LAUNCH_DATE = pd.Timestamp("2026-09-28", tz="Asia/Kolkata")


def read_database() -> dict[str, pd.DataFrame]:
    with sqlite3.connect(DATABASE) as connection:
        names = [
            "customers",
            "stores",
            "riders",
            "experiment_assignment",
            "cost_rider_by_hour",
            "cost_sheet",
            "orders",
        ]
        tables = {
            name: pd.read_sql_query(f"SELECT * FROM {name}", connection)
            for name in names
        }
    return tables


def prepare_dimensions(tables: dict[str, pd.DataFrame], orders: pd.DataFrame) -> dict[str, pd.DataFrame]:
    customers = tables["customers"].copy()
    customers["signup_date"] = pd.to_datetime(customers["signup_date"])
    customers["signup_month"] = customers["signup_date"].dt.to_period("M").astype(str)

    stores = tables["stores"].copy()
    riders = tables["riders"].copy()
    assignments = tables["experiment_assignment"].copy()

    cities = (
        pd.concat([
            stores[["city"]],
            riders[["city"]],
            customers[["city"]],
            orders[["city"]],
        ])
        .drop_duplicates()
        .sort_values("city")
        .reset_index(drop=True)
    )
    cities["city_key"] = range(1, len(cities) + 1)

    ist = pd.to_datetime(orders["created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    dates = ist.dt.normalize().dt.tz_localize(None).drop_duplicates()
    date_dim = pd.DataFrame({"date": dates.sort_values().astype(str)})
    date_dim["date"] = pd.to_datetime(date_dim["date"])
    date_dim["year"] = date_dim["date"].dt.year
    date_dim["month"] = date_dim["date"].dt.month
    date_dim["month_name"] = date_dim["date"].dt.month_name()
    date_dim["week"] = date_dim["date"].dt.isocalendar().week.astype(int)
    date_dim["day_name"] = date_dim["date"].dt.day_name()
    date_dim["is_since_launch"] = date_dim["date"] >= LAUNCH_DATE.tz_localize(None)
    date_dim["day_period"] = date_dim["date"].map(lambda value: "launch" if value >= pd.Timestamp("2026-09-28") else "pre_launch")

    hour_dim = pd.DataFrame({"hour": range(24)})
    hour_dim["hour_label"] = hour_dim["hour"].map(lambda value: f"{value:02d}:00")
    hour_dim["day_part"] = np_day_part(hour_dim["hour"])

    experiment_dim = pd.DataFrame({
        "experiment_group": ["control", "free_delivery"],
        "experiment_label": ["Control", "Free Delivery"],
    })

    return {
        "dim_customer": customers,
        "dim_store": stores,
        "dim_rider": riders,
        "dim_city": cities,
        "dim_date": date_dim,
        "dim_hour": hour_dim,
        "dim_experiment": experiment_dim,
        "experiment_assignment": assignments,
    }


def np_day_part(hours: pd.Series) -> pd.Series:
    return hours.map(lambda hour: "night" if 0 <= int(hour) <= 3 else "day")


def prepare_fact_orders(tables: dict[str, pd.DataFrame]) -> pd.DataFrame:
    orders = tables["orders"].copy()
    ist = pd.to_datetime(orders["created_at"], utc=True).dt.tz_convert("Asia/Kolkata")
    orders["created_at_ist"] = ist.map(lambda value: value.isoformat())
    orders["order_date"] = ist.dt.tz_localize(None).dt.normalize()
    orders["order_hour"] = ist.dt.hour.astype(int)
    orders["day_part"] = np_day_part(orders["order_hour"])
    orders["is_since_launch"] = orders["order_date"] >= pd.Timestamp("2026-09-28")
    orders["is_night"] = orders["day_part"].eq("night")
    orders["is_delivered"] = orders["status"].eq("DELIVERED")
    orders["is_refund"] = orders["status"].eq("REFUNDED")
    orders["is_cancelled"] = orders["status"].eq("CANCELLED")
    orders["is_on_time"] = (
        orders["is_delivered"]
        & orders["delivered_minutes"].notna()
        & orders["promised_minutes"].notna()
        & (orders["delivered_minutes"] <= orders["promised_minutes"])
    )
    orders["is_timing_available"] = (
        orders["is_delivered"]
        & orders["delivered_minutes"].notna()
        & orders["promised_minutes"].notna()
    )
    return orders


def calculate_aggregates(
    tables: dict[str, pd.DataFrame],
    fact: pd.DataFrame,
) -> dict[str, pd.DataFrame]:
    since_launch = fact[fact["is_since_launch"]]
    delivered_since_launch = since_launch[since_launch["is_delivered"]]
    refunds_since_launch = since_launch[since_launch["is_refund"]]

    delivered_count = int(delivered_since_launch.shape[0])
    night_delivered = delivered_since_launch[delivered_since_launch["is_night"]]
    day_delivered = delivered_since_launch[~delivered_since_launch["is_night"]]

    net_gmv = since_launch[since_launch["status"].isin(["DELIVERED", "REFUNDED"])].groupby(
        "city", as_index=False
    )["gmv"].sum()
    net_gmv["net_gmv_inr"] = net_gmv["gmv"].round(2)
    net_gmv = net_gmv[["city", "net_gmv_inr"]].sort_values(
        "net_gmv_inr", ascending=False
    )

    executive = pd.DataFrame([{
        "delivered_orders_all_period": int(fact["is_delivered"].sum()),
        "delivered_orders_since_launch": delivered_count,
        "night_delivered_orders_since_launch": int(len(night_delivered)),
        "night_order_share_pct": round(100.0 * len(night_delivered) / delivered_count, 2),
        "night_average_gmv_inr": round(night_delivered["gmv"].mean(), 2),
        "day_average_gmv_inr": round(day_delivered["gmv"].mean(), 2),
        "night_on_time_pct": round(
            100.0 * night_delivered["is_on_time"].sum() / night_delivered["is_on_time"].count(), 2
        ),
        "day_on_time_pct": round(
            100.0 * day_delivered["is_on_time"].sum() / day_delivered["is_on_time"].count(), 2
        ),
        "night_repeat_rate_pct": None,
        "net_gmv_since_launch_inr": round(
            since_launch[since_launch["status"].isin(["DELIVERED", "REFUNDED"])]["gmv"].sum(), 2
        ),
        "night_refund_rate_pct": None,
        "day_refund_rate_pct": None,
        "night_contribution_margin_per_order_inr": None,
        "day_contribution_margin_per_order_inr": None,
        "allocated_night_store_cost_inr": None,
        "duplicate_order_rows_removed": int(pd.read_csv(ANALYSIS / "q10_duplicate_rows_removed.csv").iloc[0, 0]),
        "raw_rows_with_utc_timestamp": int(pd.read_csv(ANALYSIS / "q11_raw_utc_timestamp_rows.csv").iloc[0, 0]),
    }])

    customers = tables["customers"]
    assignments = tables["experiment_assignment"]
    assignment_outcomes = since_launch[
        since_launch["is_delivered"] & since_launch["is_night"]
    ].groupby("customer_id").size()
    customer_itt = assignments.merge(
        customers[["customer_id", "city", "signup_date"]],
        on="customer_id",
        validate="one_to_one",
    ).merge(
        assignment_outcomes.rename("night_orders").to_frame(),
        left_on="customer_id",
        right_index=True,
        how="left",
    )
    customer_itt["night_orders"] = customer_itt["night_orders"].fillna(0).astype(int)
    customer_itt["has_night_order"] = customer_itt["night_orders"].gt(0).astype(int)
    repeat_nights = (
        customer_itt[customer_itt["night_orders"].ge(1)]
        .assign(night_repeat=lambda frame: frame["night_orders"].ge(2))
    )
    executive.loc[0, "night_repeat_rate_pct"] = round(
        100.0 * repeat_nights["night_repeat"].mean(), 2
    )

    for day_part, frame in [
        ("night", since_launch[since_launch["day_part"].eq("night")]),
        ("day", since_launch[since_launch["day_part"].eq("day")]),
    ]:
        delivered_gmv = frame.loc[frame["is_delivered"], "gmv"].sum()
        refunded_gmv = abs(frame.loc[frame["is_refund"], "gmv"].sum())
        value = round(100.0 * refunded_gmv / delivered_gmv, 2) if delivered_gmv else None
        executive.loc[0, f"{day_part}_refund_rate_pct"] = value

    hourly = (
        since_launch.groupby(
            ["order_date", "city", "store_id", "order_hour", "day_part"],
            as_index=False
        )
        .agg(
            delivered_orders=("is_delivered", "sum"),
            refund_rows=("is_refund", "sum"),
            cancelled_orders=("is_cancelled", "sum"),
            delivered_gmv=("gmv", lambda values: values[since_launch.loc[values.index, "is_delivered"]].sum()),
            refunded_gmv=("gmv", lambda values: abs(values[since_launch.loc[values.index, "is_refund"]].sum())),
            on_time_orders=("is_on_time", "sum"),
            delivered_rows_with_timing=("is_timing_available", "sum"),
        )
    )
    hourly["on_time_pct"] = (
        100.0 * hourly["on_time_orders"] / hourly["delivered_rows_with_timing"]
    ).round(2)
    hourly["refund_rate_pct"] = (
        100.0 * hourly["refunded_gmv"] / hourly["delivered_gmv"].where(
            hourly["delivered_gmv"].ne(0)
        )
    ).round(2)

    night_vs_day = []
    margin_orders = delivered_since_launch.merge(
        rider_cost if "rider_cost" in locals() else tables["cost_rider_by_hour"],
        left_on="order_hour",
        right_on="hour",
        validate="many_to_one",
    )
    cost_sheet = tables["cost_sheet"].iloc[0]
    margin_orders["net_revenue"] = (
        cost_sheet["gross_margin_on_goods"] * (margin_orders["gmv"] - margin_orders["discount"])
        + margin_orders["delivery_fee"]
    )
    margin_orders["base_contribution_margin"] = (
        margin_orders["net_revenue"]
        - margin_orders["rider_cost_per_order"]
        - cost_sheet["packaging_cost_per_order"]
    )
    night_store_nights = int(
        len(pd.date_range(pd.Timestamp("2026-09-28"), delivered_since_launch["order_date"].max(), freq="D"))
        * int(tables["stores"]["night_enabled"].sum())
    )
    total_night_store_cost = (
        night_store_nights
        * cost_sheet["night_store_cost_per_store_per_night_inr"]
    )
    night_order_count = int(margin_orders["is_night"].sum())
    for day_part, frame in delivered_since_launch.groupby("day_part"):
        refund_frame = refunds_since_launch[
            refunds_since_launch["day_part"].eq(day_part)
        ]
        delivered_gmv = frame["gmv"].sum()
        refunded_gmv = abs(refund_frame["gmv"].sum())
        margin_frame = margin_orders[margin_orders["day_part"].eq(day_part)]
        base_margin_per_order = (
            margin_frame["base_contribution_margin"].mean()
            if len(margin_frame)
            else None
        )
        contribution_margin_per_order = base_margin_per_order
        if day_part == "night" and night_order_count:
            contribution_margin_per_order -= (
                total_night_store_cost / night_order_count
            )
        night_vs_day.append({
            "day_part": day_part,
            "delivered_orders": len(frame),
            "average_gmv_inr": round(frame["gmv"].mean(), 2),
            "on_time_orders": int(frame["is_on_time"].sum()),
            "on_time_pct": round(100.0 * frame["is_on_time"].sum() / len(frame), 2),
            "delivered_gmv_inr": round(delivered_gmv, 2),
            "refunded_gmv_inr": round(refunded_gmv, 2),
            "refund_rate_pct": round(100.0 * refunded_gmv / delivered_gmv, 2) if delivered_gmv else None,
            "base_contribution_margin_per_order_inr":
                round(base_margin_per_order, 2) if base_margin_per_order is not None else None,
            "allocated_night_store_cost_inr":
                round(total_night_store_cost, 2) if day_part == "night" else 0.0,
            "contribution_margin_per_order_inr":
                round(contribution_margin_per_order, 2) if contribution_margin_per_order is not None else None,
        })
    night_vs_day_df = pd.DataFrame(night_vs_day)
    night_row = night_vs_day_df.loc[night_vs_day_df["day_part"].eq("night")].iloc[0]
    day_row = night_vs_day_df.loc[night_vs_day_df["day_part"].eq("day")].iloc[0]
    executive.loc[0, "night_contribution_margin_per_order_inr"] = night_row[
        "contribution_margin_per_order_inr"
    ]
    executive.loc[0, "day_contribution_margin_per_order_inr"] = day_row[
        "contribution_margin_per_order_inr"
    ]
    executive.loc[0, "allocated_night_store_cost_inr"] = night_row[
        "allocated_night_store_cost_inr"
    ]

    refund_rows = refunds_since_launch
    refunds = (
        refund_rows.groupby(["city", "day_part"], as_index=False)
        .agg(
            refund_rows=("order_id", "count"),
            refunded_gmv_inr=("gmv", lambda values: round(abs(values.sum()), 2)),
        )
    )
    refunds = refunds.merge(
        net_gmv.rename(columns={"net_gmv_inr": "net_gmv_inr"}),
        on="city",
        how="left",
    )

    return {
        "executive_kpis": executive,
        "city_net_gmv": net_gmv,
        "hourly_performance": hourly,
        "night_vs_day": night_vs_day_df,
        "refunds": refunds,
        "customer_itt": customer_itt,
    }


def prepare_city_profitability(
    tables: dict[str, pd.DataFrame],
    fact: pd.DataFrame,
) -> pd.DataFrame:
    cost = tables["cost_sheet"].iloc[0]
    rider_cost = tables["cost_rider_by_hour"]
    stores = tables["stores"]

    delivered = fact[
        fact["is_delivered"] & fact["is_since_launch"]
    ].copy()
    delivered["net_revenue"] = (
        cost["gross_margin_on_goods"] * (delivered["gmv"] - delivered["discount"])
        + delivered["delivery_fee"]
    )
    delivered = delivered.merge(
        rider_cost,
        left_on="order_hour",
        right_on="hour",
        validate="many_to_one",
    )
    delivered["base_margin"] = (
        delivered["net_revenue"]
        - delivered["rider_cost_per_order"]
        - cost["packaging_cost_per_order"]
    )

    net_gmv = fact[
        fact["is_since_launch"] & fact["status"].isin(["DELIVERED", "REFUNDED"])
    ].groupby("city", as_index=False)["gmv"].sum()
    net_gmv = net_gmv.rename(columns={"gmv": "net_gmv_inr"})

    city_summary = delivered.groupby("city").agg(
        delivered_orders=("order_id", "count"),
        delivered_gmv_inr=("gmv", "sum"),
        night_delivered_orders=("is_night", "sum"),
        total_base_margin_inr=("base_margin", "sum"),
    ).reset_index()

    night = delivered[delivered["is_night"]]
    night_summary = night.groupby("city").agg(
        night_delivered_gmv_inr=("gmv", "sum"),
        night_base_margin_inr=("base_margin", "sum"),
    ).reset_index()
    city_summary = city_summary.merge(night_summary, on="city", how="left")

    max_delivered_date = delivered["order_date"].max()
    launch_dates = pd.date_range(
        pd.Timestamp("2026-09-28"),
        max_delivered_date,
        freq="D",
    )
    store_count = stores[stores["night_enabled"] == 1].groupby("city").size()
    city_summary["night_enabled_store_count"] = city_summary["city"].map(store_count).fillna(0).astype(int)
    city_summary["launch_store_nights"] = (
        city_summary["night_enabled_store_count"] * len(launch_dates)
    )
    city_summary["allocated_night_store_cost_inr"] = (
        city_summary["launch_store_nights"]
        * cost["night_store_cost_per_store_per_night_inr"]
    )
    city_summary["night_contribution_margin_per_order_inr"] = (
        city_summary["night_base_margin_inr"]
        - city_summary["allocated_night_store_cost_inr"]
    ) / city_summary["night_delivered_orders"].replace(0, pd.NA)
    city_summary["night_contribution_margin_per_order_inr"] = (
        city_summary["night_contribution_margin_per_order_inr"].astype(float).round(2)
    )

    city_summary = city_summary.merge(net_gmv, on="city", how="left")
    city_summary["net_gmv_inr"] = city_summary["net_gmv_inr"].round(2)
    city_summary["city_rank_by_net_gmv"] = city_summary["net_gmv_inr"].rank(
        method="min", ascending=False
    ).astype(int)
    city_summary["city_rank_by_night_margin"] = city_summary[
        "night_contribution_margin_per_order_inr"
    ].rank(method="min", ascending=True).astype(int)
    return city_summary.sort_values("city_rank_by_net_gmv")


def validate_against_sql_results(
    results: dict[str, pd.DataFrame],
    city_profitability: pd.DataFrame,
) -> dict[str, object]:
    validation = {}

    sql_delivered = int(pd.read_csv(ANALYSIS / "q01_delivered_orders.csv").iloc[0, 0])
    validation["q01_delivered_orders"] = (
        sql_delivered,
        int(results["executive_kpis"]["delivered_orders_all_period"].iloc[0]),
    )

    sql_city = pd.read_csv(ANALYSIS / "q02_net_gmv_by_city.csv")
    sql_city_map = dict(zip(sql_city["city"], sql_city["net_gmv_inr"]))
    powerbi_city_map = dict(zip(
        city_profitability["city"], city_profitability["net_gmv_inr"]
    ))
    validation["q02_city_net_gmv"] = (
        sql_city_map,
        powerbi_city_map,
    )

    sql_night_share = float(
        pd.read_csv(ANALYSIS / "q03_night_order_share.csv").iloc[0]["night_order_share_pct"]
    )
    powerbi_night_share = float(
        results["executive_kpis"]["night_order_share_pct"].iloc[0]
    )
    validation["q03_night_share"] = (sql_night_share, powerbi_night_share)

    sql_average = pd.read_csv(ANALYSIS / "q04_average_gmv.csv").set_index("day_part")["average_gmv_inr"]
    powerbi_average = results["executive_kpis"].iloc[0]
    validation["q04_average_gmv"] = (
        {"night": float(sql_average["night"]), "day": float(sql_average["day"])},
        {
            "night": float(powerbi_average["night_average_gmv_inr"]),
            "day": float(powerbi_average["day_average_gmv_inr"]),
        },
    )

    sql_on_time = pd.read_csv(ANALYSIS / "q05_on_time_percentage.csv").set_index("day_part")["on_time_pct"]
    validation["q05_on_time"] = (
        {"night": float(sql_on_time["night"]), "day": float(sql_on_time["day"])},
        {
            "night": float(powerbi_average["night_on_time_pct"]),
            "day": float(powerbi_average["day_on_time_pct"]),
        },
    )

    sql_margin = pd.read_csv(ANALYSIS / "q06_contribution_margin.csv").set_index("day_part")[
        "contribution_margin_per_order_inr"
    ]
    powerbi_night_vs_day = results["night_vs_day"].set_index("day_part")
    validation["q06_night_margin_reference"] = (
        float(sql_margin["night"]),
        float(powerbi_night_vs_day.loc["night", "contribution_margin_per_order_inr"]),
    )

    sql_refund = pd.read_csv(ANALYSIS / "q09_refund_rate.csv").set_index("day_part")["refund_rate_pct"]
    validation["q09_refund_rate"] = (
        {"night": float(sql_refund["night"]), "day": float(sql_refund["day"])},
        {
            "night": float(powerbi_average["night_refund_rate_pct"]),
            "day": float(powerbi_average["day_refund_rate_pct"]),
        },
    )

    experiment = pd.read_csv(ANALYSIS / "experiment_results.csv")
    powerbi_experiment = pd.read_csv(OUTPUT / "experiment_results.csv")
    validation["experiment_results"] = (
        experiment.set_index("experiment_group").to_dict("index"),
        powerbi_experiment.set_index("experiment_group").to_dict("index"),
    )

    for key, (sql_value, powerbi_value) in list(validation.items()):
        if key in {"q02_city_net_gmv", "q04_average_gmv", "q05_on_time", "q09_refund_rate"}:
            if isinstance(sql_value, dict):
                assert all(
                    abs(float(sql_value[k]) - float(powerbi_value[k])) < 0.02
                    for k in sql_value
                ), f"{key} mismatch"
        elif key in {"q01_delivered_orders", "q03_night_share"}:
            if key == "q01_delivered_orders":
                assert sql_value == powerbi_value, f"{key} mismatch"
            else:
                assert abs(sql_value - powerbi_value) < 0.02, f"{key} mismatch"
        elif key == "q06_night_margin_reference":
            assert abs(sql_value - powerbi_value) < 0.02, f"{key} mismatch"
        elif key == "experiment_results":
            compare_columns = [
                "assigned_users",
                "night_orders",
                "night_orders_per_assigned_user",
                "relative_lift_pct",
                "welch_ci_low",
                "welch_ci_high",
            ]
            for column in compare_columns:
                left = experiment.set_index("experiment_group")[column]
                right = powerbi_experiment.set_index("experiment_group")[column]
                for group in left.index:
                    left_value = left.loc[group]
                    right_value = right.loc[group]
                    if pd.isna(left_value) or pd.isna(right_value):
                        assert pd.isna(left_value) and pd.isna(right_value), f"{key}.{column}.{group} mismatch"
                    else:
                        assert abs(float(left_value) - float(right_value)) < 1e-9, f"{key}.{column}.{group} mismatch"

    return validation


def export_outputs(
    tables: dict[str, pd.DataFrame],
    dimensions: dict[str, pd.DataFrame],
    fact: pd.DataFrame,
    results: dict[str, pd.DataFrame],
    city_profitability: pd.DataFrame,
) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for name in [
        "dim_customer",
        "dim_store",
        "dim_rider",
        "dim_city",
        "dim_date",
        "dim_hour",
        "dim_experiment",
    ]:
        dimensions[name].to_csv(OUTPUT / f"{name}.csv", index=False)
    dimensions["experiment_assignment"].to_csv(
        OUTPUT / "experiment_customer_level.csv", index=False
    )
    fact.to_csv(OUTPUT / "fact_orders.csv", index=False)

    result_names = [
        "executive_kpis",
        "hourly_performance",
        "night_vs_day",
        "refunds",
    ]
    for name in result_names:
        results[name].to_csv(OUTPUT / f"{name}.csv", index=False)
    city_profitability.to_csv(OUTPUT / "city_profitability.csv", index=False)

    experiment_overall = pd.read_csv(ANALYSIS / "experiment_results.csv")
    experiment_overall.to_csv(OUTPUT / "experiment_results.csv", index=False)
    experiment_segment = pd.read_csv(ANALYSIS / "experiment_segment_results.csv")
    experiment_segment.to_csv(OUTPUT / "experiment_segment_results.csv", index=False)

    customer_itt = results["customer_itt"]
    customer_itt.to_csv(OUTPUT / "experiment_customer_level.csv", index=False)


def write_data_dictionary() -> None:
    rows = [
        ("fact_orders", "order_id", "Text", "Primary key for one cleaned order transaction."),
        ("fact_orders", "customer_id", "Text", "Foreign key to dim_customer."),
        ("fact_orders", "store_id", "Text", "Foreign key to dim_store."),
        ("fact_orders", "rider_id", "Text", "Foreign key to dim_rider."),
        ("fact_orders", "city", "Text", "Canonical city name."),
        ("fact_orders", "created_at_ist", "Text", "Timezone-aware IST order timestamp."),
        ("fact_orders", "order_date", "Date", "IST calendar date."),
        ("fact_orders", "order_hour", "Integer", "IST hour 0-23."),
        ("fact_orders", "day_part", "Text", "Night for hours 0-3; otherwise day."),
        ("fact_orders", "status", "Text", "DELIVERED, REFUNDED, or CANCELLED."),
        ("fact_orders", "gmv", "Currency", "Original cleaned GMV; refunds are negative."),
        ("fact_orders", "discount", "Currency", "Order discount."),
        ("fact_orders", "delivery_fee", "Currency", "Order delivery fee."),
        ("fact_orders", "promised_minutes", "Integer", "Promised delivery minutes."),
        ("fact_orders", "delivered_minutes", "Decimal", "Actual delivery minutes; null is status-meaningful."),
        ("fact_orders", "is_delivered", "Boolean", "True when status equals DELIVERED."),
        ("fact_orders", "is_refund", "Boolean", "True when status equals REFUNDED."),
        ("fact_orders", "is_cancelled", "Boolean", "True when status equals CANCELLED."),
        ("fact_orders", "is_on_time", "Boolean", "Delivered and delivered_minutes <= promised_minutes."),
        ("fact_orders", "is_since_launch", "Boolean", "IST date is at or after 2026-09-28."),
        ("executive_kpis", "night_order_share_pct", "Percentage", "Night delivered orders / delivered orders since launch."),
        ("executive_kpis", "night_repeat_rate_pct", "Percentage", "Customers with 2+ night orders / customers with 1+ night orders."),
        ("city_profitability", "net_gmv_inr", "Currency", "Delivered GMV plus refunded negative GMV since launch."),
        ("city_profitability", "night_contribution_margin_per_order_inr", "Currency", "Night base margin minus allocated city night-store cost, divided by night orders."),
        ("hourly_performance", "on_time_pct", "Percentage", "On-time delivered rows with timing available / delivered rows with timing available."),
        ("hourly_performance", "refund_rate_pct", "Percentage", "Absolute refund GMV / delivered GMV in the aggregation grain."),
        ("night_vs_day", "contribution_margin_per_order_inr", "Currency", "Night/day base margin after the exact fixed night-store allocation."),
        ("refunds", "refund_rows", "Integer", "Count of cleaned REFUNDED rows."),
        ("refunds", "refunded_gmv_inr", "Currency", "Absolute value of refunded negative GMV."),
        ("experiment_customer_level", "night_orders", "Integer", "Distinct delivered night order IDs for one assigned customer since launch."),
        ("experiment_customer_level", "has_night_order", "Integer", "1 if night_orders >= 1; 0 is retained."),
        ("experiment_results", "orders_per_assigned_user", "Decimal", "Night delivered orders / all assigned users in the group."),
        ("experiment_results", "relative_lift_pct", "Percentage", "(Treatment/control - 1) * 100."),
        ("experiment_results", "proportion_point_lift", "Decimal", "Treatment share minus control share; not a percentage lift."),
    ]
    data_dictionary = pd.DataFrame(
        rows,
        columns=["table_or_export", "metric_or_column", "data_type", "definition"],
    )
    data_dictionary.to_csv(OUTPUT / "data_dictionary.csv", index=False)
    md = "# Zippto Night Owl — Power BI Data Dictionary\n\n"
    md += "| Table/export | Metric or column | Data type | Definition |\n"
    md += "|---|---|---|---|\n"
    md += "\n".join(
        f"| `{row[0]}` | `{row[1]}` | {row[2]} | {row[3]} |"
        for row in rows
    )
    (OUTPUT / "data_dictionary.md").write_text(md, encoding="utf-8")


def write_metric_definitions() -> None:
    text = """# Zippto Night Owl — Metric Definitions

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
"""
    (OUTPUT / "metric_definitions.md").write_text(text, encoding="utf-8")


def write_dashboard_spec() -> None:
    text = """# Zippto Night Owl — Power BI Dashboard Specification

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
"""
    (OUTPUT / "powerbi_dashboard_spec.md").write_text(text, encoding="utf-8")


def write_preparation_report(validation: dict[str, object]) -> None:
    lines = ["# Zippto Night Owl — Power BI Data Preparation Report", "", "## Validation"]
    for name, values in validation.items():
        lines.append(f"- **{name}:** passed")
    lines += [
        "",
        "## Export location",
        "",
        "`data/processed/powerbi/`",
        "",
        "## Unmodified sources",
        "",
        "- `data/zippto_night_owl.db`",
        "- `data/processed/` cleaned sources",
        "- `data/processed/analysis_outputs/` existing SQL and experiment exports",
    ]
    (OUTPUT / "powerbi_preparation_report.md").write_text(
        "\n".join(lines), encoding="utf-8"
    )


def main() -> None:
    tables = read_database()
    fact = prepare_fact_orders(tables)
    dimensions = prepare_dimensions(tables, fact)
    results = calculate_aggregates(tables, fact)
    city_profitability = prepare_city_profitability(tables, fact)

    export_outputs(tables, dimensions, fact, results, city_profitability)
    validation = validate_against_sql_results(results, city_profitability)
    write_data_dictionary()
    write_metric_definitions()
    write_dashboard_spec()
    write_preparation_report(validation)

    print("Power BI exports:")
    for path in sorted(OUTPUT.glob("*")):
        print(f"  {path.name}: {path.stat().st_size:,} bytes")
    print("\nValidation:")
    for name, values in validation.items():
        print(name, values)


if __name__ == "__main__":
    main()
