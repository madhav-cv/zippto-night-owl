from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st


ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "processed" / "powerbi"
LAUNCH_DATE = pd.Timestamp("2026-09-28").date()
ALL_CITIES = "All cities"
COLORS = {
    "night": "#6C63FF",
    "day": "#16A085",
    "control": "#7B8794",
    "free_delivery": "#0B6E69",
    "priority": "#D97706",
}

REQUIRED_COLUMNS = {
    "executive_kpis.csv": {
        "night_repeat_rate_pct",
        "allocated_night_store_cost_inr",
    },
    "night_vs_day.csv": {
        "day_part",
        "average_gmv_inr",
        "on_time_pct",
        "refund_rate_pct",
        "contribution_margin_per_order_inr",
        "allocated_night_store_cost_inr",
    },
    "city_profitability.csv": {
        "city",
        "night_delivered_orders",
        "night_enabled_store_count",
        "launch_store_nights",
        "allocated_night_store_cost_inr",
        "night_contribution_margin_per_order_inr",
    },
    "hourly_performance.csv": {
        "order_date",
        "city",
        "order_hour",
        "day_part",
        "delivered_orders",
        "delivered_gmv",
        "refunded_gmv",
        "on_time_orders",
        "delivered_rows_with_timing",
    },
    "experiment_results.csv": {
        "experiment_group",
        "assigned_users",
        "night_orders_per_assigned_user",
        "relative_lift_pct",
        "welch_ci_low",
        "welch_ci_high",
    },
    "experiment_segment_results.csv": {
        "segment_type",
        "segment",
        "control_assigned_users",
        "treatment_assigned_users",
        "control_mean_orders",
        "treatment_mean_orders",
        "absolute_lift",
        "relative_lift_pct",
        "welch_ci_low",
        "welch_ci_high",
    },
}


st.set_page_config(
    page_title="Zippto Night Owl | Business Dashboard",
    page_icon="🌙",
    layout="wide",
)


@st.cache_data
def load_dashboard_data() -> dict[str, pd.DataFrame]:
    missing = [
        DATA_DIR / filename
        for filename in REQUIRED_COLUMNS
        if not (DATA_DIR / filename).is_file()
    ]
    if missing:
        st.error(
            "Required dashboard data file(s) are missing:\n\n"
            + "\n".join(f"- `{path.relative_to(ROOT)}`" for path in missing)
            + "\n\nRun `python src/prepare_powerbi.py` from the project root to "
            "regenerate the prepared exports."
        )
        st.stop()

    frames = {
        filename.removesuffix(".csv"): pd.read_csv(DATA_DIR / filename)
        for filename in REQUIRED_COLUMNS
    }
    for filename, columns in REQUIRED_COLUMNS.items():
        frame = frames[filename.removesuffix(".csv")]
        absent = columns.difference(frame.columns)
        if absent:
            st.error(
                f"`{filename}` is missing required column(s): "
                + ", ".join(sorted(absent))
            )
            st.stop()

    hourly = frames["hourly_performance"]
    hourly["order_date"] = pd.to_datetime(hourly["order_date"], errors="raise").dt.date
    numeric_columns = {
        "hourly_performance": [
            "order_hour",
            "delivered_orders",
            "delivered_gmv",
            "refunded_gmv",
            "on_time_orders",
            "delivered_rows_with_timing",
        ],
        "night_vs_day": [
            "average_gmv_inr",
            "on_time_pct",
            "refund_rate_pct",
            "contribution_margin_per_order_inr",
            "allocated_night_store_cost_inr",
        ],
        "city_profitability": [
            "night_contribution_margin_per_order_inr",
            "night_delivered_orders",
            "night_enabled_store_count",
            "launch_store_nights",
            "allocated_night_store_cost_inr",
        ],
    }
    for name, columns in numeric_columns.items():
        for column in columns:
            frames[name][column] = pd.to_numeric(frames[name][column], errors="raise")
    return frames


def money(value: float) -> str:
    return f"₹{value:,.2f}"


def apply_fact_filters(
    hourly: pd.DataFrame,
    start_date,
    end_date,
    cities: list[str],
    day_part: str,
) -> pd.DataFrame:
    filtered = hourly.loc[
        hourly["order_date"].between(start_date, end_date)
    ].copy()
    if cities:
        filtered = filtered.loc[filtered["city"].isin(cities)]
    if day_part != "All":
        filtered = filtered.loc[
            filtered["day_part"].eq(day_part.lower())
        ]
    return filtered


def group_rates(frame: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for day_part in ("night", "day"):
        part = frame.loc[frame["day_part"].eq(day_part)]
        delivered = part["delivered_orders"].sum()
        delivered_gmv = part["delivered_gmv"].sum()
        refunded_gmv = part["refunded_gmv"].sum()
        timed_deliveries = part["delivered_rows_with_timing"].sum()
        on_time = part["on_time_orders"].sum()
        rows.append(
            {
                "day_part": day_part,
                "delivered_orders": delivered,
                "average_gmv_inr": delivered_gmv / delivered if delivered else 0.0,
                "on_time_pct": 100 * on_time / timed_deliveries
                if timed_deliveries
                else 0.0,
                "refund_rate_pct": 100 * refunded_gmv / delivered_gmv
                if delivered_gmv
                else 0.0,
            }
        )
    return pd.DataFrame(rows)


def experiment_summary(
    overall: pd.DataFrame,
    segments: pd.DataFrame,
    cities: list[str],
) -> tuple[pd.DataFrame, float | None, float | None]:
    if not cities:
        rows = overall.set_index("experiment_group").loc[
            ["control", "free_delivery"]
        ]
        summary = pd.DataFrame(
            {
                "experiment_group": ["control", "free_delivery"],
                "assigned_users": rows["assigned_users"].to_numpy(),
                "orders_per_assigned_user": rows[
                    "night_orders_per_assigned_user"
                ].to_numpy(),
            }
        )
        treatment = rows.loc["free_delivery"]
        return (
            summary,
            float(treatment["welch_ci_low"]),
            float(treatment["welch_ci_high"]),
        )

    city_rows = segments.loc[
        segments["segment_type"].eq("city")
        & segments["segment"].isin(cities)
    ]
    if city_rows.empty:
        return pd.DataFrame(), None, None

    control_users = city_rows["control_assigned_users"].sum()
    treatment_users = city_rows["treatment_assigned_users"].sum()
    control_mean = (
        city_rows["control_mean_orders"] * city_rows["control_assigned_users"]
    ).sum() / control_users
    treatment_mean = (
        city_rows["treatment_mean_orders"] * city_rows["treatment_assigned_users"]
    ).sum() / treatment_users
    return (
        pd.DataFrame(
            {
                "experiment_group": ["control", "free_delivery"],
                "assigned_users": [control_users, treatment_users],
                "orders_per_assigned_user": [control_mean, treatment_mean],
            }
        ),
        None,
        None,
    )


def chart_theme(fig, height: int = 360):
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(l=16, r=16, t=36, b=16),
        legend_title_text="",
        font=dict(color="#25324B"),
    )
    return fig


data = load_dashboard_data()
hourly = data["hourly_performance"]
post_launch = hourly.loc[hourly["order_date"] >= LAUNCH_DATE]
if post_launch.empty:
    st.error("No prepared hourly data exists on or after the launch date.")
    st.stop()

city_names = sorted(post_launch["city"].dropna().unique().tolist())
min_date = post_launch["order_date"].min()
max_date = post_launch["order_date"].max()

st.markdown(
    """
    <style>
      .block-container {padding-top: 1.5rem; padding-bottom: 2rem;}
      [data-testid="stMetric"] {
        background: linear-gradient(145deg, #172337 0%, #22354B 100%);
        border: 1px solid #3B5068;
        padding: 14px 16px; border-radius: 12px;
        box-shadow: 0 6px 18px rgba(0, 0, 0, 0.18);
      }
      [data-testid="stMetricLabel"],
      [data-testid="stMetricLabel"] *,
      [data-testid="stMetricDelta"],
      [data-testid="stMetricDelta"] *,
      [data-testid="stMetric"] [data-testid="stCaptionContainer"],
      [data-testid="stMetric"] [data-testid="stCaptionContainer"] * {
        color: #D9E3F0 !important;
        opacity: 1 !important;
      }
      [data-testid="stMetricValue"],
      [data-testid="stMetricValue"] * {
        color: #FFFFFF !important;
        opacity: 1 !important;
      }
      [data-testid="stMetricDelta"] svg {
        fill: currentColor;
        stroke: currentColor;
      }
      [data-testid="stCaptionContainer"],
      [data-testid="stCaptionContainer"] * {
        color: #C8D3E1 !important;
        opacity: 1 !important;
      }
      .section-note {color: #D5DFEC !important; font-size: 0.92rem;}
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("Zippto Night Owl")
st.caption("Are late-night orders making or losing money?")

with st.sidebar:
    st.header("Dashboard filters")
    selected_cities_option = st.multiselect(
        "City",
        options=[ALL_CITIES, *city_names],
        default=[ALL_CITIES],
    )
    selected_cities = (
        []
        if not selected_cities_option or ALL_CITIES in selected_cities_option
        else selected_cities_option
    )
    selected_range = st.date_input(
        "Date range (IST)",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if isinstance(selected_range, (tuple, list)) and len(selected_range) == 2:
        start_date, end_date = selected_range
    elif isinstance(selected_range, (tuple, list)):
        start_date = end_date = selected_range[0]
    else:
        start_date = end_date = selected_range
    day_part_option = st.selectbox("Day Part", ["All", "Night", "Day"])
    st.caption("Night is 00:00–03:59 IST. Analysis begins 28 September 2026.")

filtered = apply_fact_filters(
    hourly, start_date, end_date, selected_cities, day_part_option
)
comparison_base = apply_fact_filters(
    hourly, start_date, end_date, selected_cities, "All"
)

if filtered.empty:
    st.warning("No prepared order aggregates match the selected filters.")
    filtered_metrics = {
        "delivered_orders": 0,
        "delivered_gmv": 0.0,
        "refunded_gmv": 0.0,
    }
else:
    filtered_metrics = {
        "delivered_orders": filtered["delivered_orders"].sum(),
        "delivered_gmv": filtered["delivered_gmv"].sum(),
        "refunded_gmv": filtered["refunded_gmv"].sum(),
    }

base_night_orders = comparison_base.loc[
    comparison_base["day_part"].eq("night"), "delivered_orders"
].sum()
base_delivered_orders = comparison_base["delivered_orders"].sum()
night_share = (
    100 * base_night_orders / base_delivered_orders
    if base_delivered_orders
    else 0.0
)
net_gmv = filtered_metrics["delivered_gmv"] - filtered_metrics["refunded_gmv"]
average_order_value = (
    filtered_metrics["delivered_gmv"] / filtered_metrics["delivered_orders"]
    if filtered_metrics["delivered_orders"]
    else 0.0
)

tabs = st.tabs(
    [
        "Executive overview",
        "Night vs day",
        "City profitability",
        "Hourly performance",
        "Free-delivery experiment",
    ]
)

with tabs[0]:
    st.subheader("Executive overview")
    st.caption(
        f"Selected delivered-order metrics · {start_date:%d %b %Y}–"
        f"{end_date:%d %b %Y} IST · "
        f"{', '.join(selected_cities) if selected_cities else 'All cities'}"
    )
    if day_part_option != "All":
        st.caption(
            "Delivered orders, net GMV, and average order value follow the Day Part "
            "filter. Night Order Share remains night orders divided by all delivered "
            "orders for the selected city/date range."
        )
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Delivered orders", f"{filtered_metrics['delivered_orders']:,.0f}")
    k2.metric("Net GMV", money(net_gmv))
    k3.metric("Average order value", money(average_order_value))
    k4.metric("Night order share", f"{night_share:.2f}%")

    rates = group_rates(comparison_base)
    chart_left, chart_right = st.columns(2)
    with chart_left:
        gmv_chart = px.bar(
            rates,
            x="day_part",
            y="average_gmv_inr",
            color="day_part",
            color_discrete_map=COLORS,
            labels={"day_part": "Day part", "average_gmv_inr": "Average GMV (₹)"},
            title="Average delivered GMV by day part",
        )
        st.plotly_chart(chart_theme(gmv_chart), width="stretch")
    with chart_right:
        city_net = data["city_profitability"]
        if selected_cities:
            city_net = city_net.loc[city_net["city"].isin(selected_cities)]
        city_chart = px.bar(
            city_net.sort_values("net_gmv_inr", ascending=True),
            x="net_gmv_inr",
            y="city",
            orientation="h",
            labels={"net_gmv_inr": "Net GMV since launch (₹)", "city": ""},
            title="Net GMV by city · since launch",
        )
        st.plotly_chart(chart_theme(city_chart), width="stretch")
    st.caption(
        "The city net-GMV chart uses the verified full-launch city aggregate; "
        "date and Day Part filters do not change that reference."
    )

with tabs[1]:
    st.subheader("Night vs day economics")
    st.markdown(
        '<p class="section-note">The paired comparisons use both day parts for '
        "the selected city/date range. The Day Part control filters the operational "
        "KPI and hourly views, not paired benchmarks.</p>",
        unsafe_allow_html=True,
    )
    selected_rates = group_rates(comparison_base)
    margin = data["night_vs_day"].set_index("day_part").loc[["night", "day"]]
    mc1, mc2 = st.columns(2)
    mc1.metric(
        "Night contribution margin / order",
        money(float(margin.loc["night", "contribution_margin_per_order_inr"])),
    )
    mc2.metric(
        "Day contribution margin / order",
        money(float(margin.loc["day", "contribution_margin_per_order_inr"])),
    )

    cols = st.columns(3)
    for col, metric, title, suffix in [
        (cols[0], "contribution_margin_per_order_inr", "Contribution margin / order", "₹"),
        (cols[1], "on_time_pct", "On-time delivery", "%"),
        (cols[2], "refund_rate_pct", "Refund rate", "%"),
    ]:
        if metric in margin.columns:
            chart_data = margin.reset_index()[["day_part", metric]].copy()
        else:
            chart_data = selected_rates[["day_part", metric]].copy()
        figure = px.bar(
            chart_data,
            x="day_part",
            y=metric,
            color="day_part",
            color_discrete_map=COLORS,
            labels={"day_part": "Day part", metric: f"{title} ({suffix})"},
            title=title,
        )
        col.plotly_chart(chart_theme(figure, 320), width="stretch")

    night_cost = float(margin.loc["night", "allocated_night_store_cost_inr"])
    st.info(
        f"**Fixed night-store cost assumption:** ₹{night_cost:,.0f} for the "
        "launch period is allocated across delivered night orders, including "
        "the cost of night-enabled store-nights with zero orders. The displayed "
        "contribution margins are verified full-launch references; they are not "
        "recomputed for the selected city or date range."
    )
    repeat_rate = float(data["executive_kpis"].iloc[0]["night_repeat_rate_pct"])
    st.metric("Night repeat rate · full launch period", f"{repeat_rate:.2f}%")

with tabs[2]:
    st.subheader("City-level night profitability")
    st.caption(
        "Verified full-launch contribution margin per delivered night order. "
        "The City filter applies; the margin is not recalculated by date or Day Part."
    )
    city_data = data["city_profitability"].copy()
    if selected_cities:
        city_data = city_data.loc[city_data["city"].isin(selected_cities)]
    city_data = city_data.sort_values(
        "night_contribution_margin_per_order_inr", ascending=True
    )
    city_data["market_type"] = city_data["city"].map(
        lambda city: "Priority market" if city in {"Hyderabad", "Gurugram"} else "Other"
    )
    city_figure = px.bar(
        city_data,
        x="night_contribution_margin_per_order_inr",
        y="city",
        orientation="h",
        color="market_type",
        color_discrete_map={
            "Priority market": COLORS["priority"],
            "Other": COLORS["day"],
        },
        hover_data={
            "night_delivered_orders": True,
            "allocated_night_store_cost_inr": ":,.0f",
            "market_type": False,
        },
        labels={
            "night_contribution_margin_per_order_inr": "Contribution margin / order (₹)",
            "city": "",
            "market_type": "",
            "night_delivered_orders": "Night orders",
            "allocated_night_store_cost_inr": "Allocated store cost (₹)",
        },
        title="Night contribution margin per delivered order",
    )
    city_figure.add_vline(x=0, line_dash="dash", line_color="#6B7280")
    st.plotly_chart(chart_theme(city_figure, 400), width="stretch")
    priorities = city_data.loc[
        city_data["city"].isin(["Hyderabad", "Gurugram"])
    ].sort_values("night_contribution_margin_per_order_inr")
    if not priorities.empty:
        st.warning(
            "Priority markets for CFO and operations review: "
            + ", ".join(
                f"{row.city} ({money(row.night_contribution_margin_per_order_inr)}/order)"
                for row in priorities.itertuples()
            )
            + "."
        )
    cost_total = city_data["allocated_night_store_cost_inr"].sum()
    store_nights = (
        city_data["night_enabled_store_count"] * city_data["launch_store_nights"]
    ).sum()
    st.caption(
        f"Selected-city allocation represented in this view: {store_nights:,.0f} "
        f"store-nights and {money(float(cost_total))}. This allocation is based on "
        "night-enabled stores and launch-period nights, including zero-order nights."
    )

with tabs[3]:
    st.subheader("Hourly delivered-order trend")
    st.caption(
        f"Aggregated over the selected date range and city/day-part filters · "
        f"{start_date:%d %b %Y}–{end_date:%d %b %Y} IST"
    )
    hourly_totals = (
        filtered.groupby("order_hour", as_index=True)["delivered_orders"]
        .sum()
        .reindex(range(24), fill_value=0)
        .rename_axis("order_hour")
        .reset_index()
    )
    hourly_totals["hour_label"] = hourly_totals["order_hour"].map(
        lambda hour: f"{hour:02d}:00"
    )
    line = px.line(
        hourly_totals,
        x="hour_label",
        y="delivered_orders",
        markers=True,
        labels={"hour_label": "IST hour", "delivered_orders": "Delivered orders"},
        title="Delivered orders across 24 hours",
    )
    line.update_traces(line_color=COLORS["night"], line_width=3)
    line.update_xaxes(categoryorder="array", categoryarray=hourly_totals["hour_label"])
    st.plotly_chart(chart_theme(line, 420), width="stretch")

with tabs[4]:
    st.subheader("Free-delivery experiment")
    st.markdown(
        '<p class="section-note">Intent-to-treat comparison: night delivered '
        "orders per assigned customer since launch. Zero-order users remain in "
        "the assignment denominator.</p>",
        unsafe_allow_html=True,
    )
    experiment, ci_low, ci_high = experiment_summary(
        data["experiment_results"], data["experiment_segment_results"], selected_cities
    )
    if experiment.empty:
        st.warning("No city-level experiment results match the selected city filter.")
    else:
        control_mean = float(
            experiment.loc[
                experiment["experiment_group"].eq("control"),
                "orders_per_assigned_user",
            ].iloc[0]
        )
        treatment_mean = float(
            experiment.loc[
                experiment["experiment_group"].eq("free_delivery"),
                "orders_per_assigned_user",
            ].iloc[0]
        )
        lift = 100 * (treatment_mean / control_mean - 1) if control_mean else 0.0
        ec1, ec2, ec3 = st.columns(3)
        ec1.metric("Control · orders / assigned user", f"{control_mean:.4f}")
        ec2.metric("Free delivery · orders / assigned user", f"{treatment_mean:.4f}")
        ec3.metric("Relative frequency lift", f"{lift:.2f}%")

        experiment_figure = px.bar(
            experiment,
            x="experiment_group",
            y="orders_per_assigned_user",
            color="experiment_group",
            color_discrete_map=COLORS,
            labels={
                "experiment_group": "Assignment group",
                "orders_per_assigned_user": "Night orders per assigned user",
            },
            title="Night orders per assigned user",
        )
        st.plotly_chart(chart_theme(experiment_figure), width="stretch")
        if ci_low is not None and ci_high is not None:
            st.caption(
                f"Overall Welch 95% CI for absolute lift: "
                f"{ci_low:.4f} to {ci_high:.4f} orders per assigned user."
            )
        elif len(selected_cities) > 1:
            st.caption(
                "Selected-city means are weighted by assigned-user counts from the "
                "verified city aggregates; no combined confidence interval is available."
            )

    segment_data = data["experiment_segment_results"]
    city_segments = segment_data.loc[segment_data["segment_type"].eq("city")]
    if selected_cities:
        city_segments = city_segments.loc[city_segments["segment"].isin(selected_cities)]
    cohort_segments = segment_data.loc[
        segment_data["segment_type"].eq("signup_cohort")
    ]
    seg_city, seg_cohort = st.columns(2)
    for col, frame, title in [
        (seg_city, city_segments, "City segment · relative lift"),
        (seg_cohort, cohort_segments, "Signup cohort · relative lift"),
    ]:
        if frame.empty:
            col.info("No segment rows match the current City filter.")
            continue
        fig = px.bar(
            frame.sort_values("relative_lift_pct"),
            x="relative_lift_pct",
            y="segment",
            orientation="h",
            hover_data={
                "absolute_lift": ":.4f",
                "welch_ci_low": ":.4f",
                "welch_ci_high": ":.4f",
                "relative_lift_pct": ":.2f",
            },
            labels={"relative_lift_pct": "Relative frequency lift (%)", "segment": ""},
            title=title,
        )
        fig.add_vline(x=0, line_dash="dash", line_color="#6B7280")
        col.plotly_chart(chart_theme(fig, 340), width="stretch")
    st.caption(
        "Hover over a segment bar for absolute lift and the Welch 95% interval "
        "in orders per assigned user. Segment comparisons are exploratory."
    )

    st.info(
        "**Interpretation and limits:** The 14.85% overall frequency lift is not "
        "profitability evidence. Night contribution is negative; more orders can "
        "increase costs. Experiment results are fixed to the full since-launch "
        "assignment window, so date and Day Part filters do not change them. "
        "The source has no treatment-compliance measure or experiment-arm-specific "
        "fixed-store-cost allocation. City and signup-cohort segments are exploratory."
    )
