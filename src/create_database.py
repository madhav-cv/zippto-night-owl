"""Create the Zippto Night Owl SQLite database and run Phase 3 SQL analysis."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
ANALYSIS_OUTPUT = PROCESSED / "analysis_outputs"
DATABASE = ROOT / "data" / "zippto_night_owl.db"
SCHEMA = ROOT / "sql" / "schema.sql"
BUSINESS_SQL = ROOT / "sql" / "business_questions.sql"
REPORT = ROOT / "reports" / "business_analysis_report.md"

LAUNCH_DATE = "2026-09-28"
RAW_ARCHIVE = ROOT / "data" / "raw" / "1797833337810-zippto_night_owl_v1.1.zip"

CSV_TABLES = {
    "customers": "customers",
    "stores": "stores",
    "riders": "riders",
    "experiment_assignment": "experiment_assignment",
    "cost_rider_by_hour": "cost_rider_by_hour",
    "orders": "orders",
}


def read_raw_metadata() -> dict[str, int]:
    """Read only audit metadata needed for questions 10 and 11 from the raw ZIP."""
    with ZipFile(RAW_ARCHIVE) as archive:
        raw_orders = pd.read_csv(
            BytesIO(archive.read("orders.csv"))
        )
    exact_duplicate_extra = int(raw_orders.duplicated(keep="first").sum())
    repeated_id_extra = int(raw_orders["order_id"].duplicated(keep="first").sum())
    utc_rows = int(raw_orders["created_at"].astype("string").str.endswith("Z").sum())
    return {
        "raw_row_count": len(raw_orders),
        "exact_duplicate_extra": exact_duplicate_extra,
        "duplicate_order_id_extra": repeated_id_extra,
        "duplicate_order_rows_removed": repeated_id_extra,
        "raw_utc_timestamp_rows": utc_rows,
    }


def create_database() -> sqlite3.Connection:
    """Recreate the database and import cleaned datasets plus cost metadata."""
    if DATABASE.exists():
        DATABASE.unlink()

    connection = sqlite3.connect(DATABASE)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))

    for csv_name, table_name in CSV_TABLES.items():
        frame = pd.read_csv(PROCESSED / f"{csv_name}.csv")
        if table_name == "orders":
            frame["is_test"] = frame["is_test"].astype(bool).astype(int)
        elif table_name == "stores":
            frame["night_enabled"] = frame["night_enabled"].astype(bool).astype(int)
        frame.to_sql(table_name, connection, if_exists="append", index=False)

    cost_sheet = json.loads(
        (PROCESSED / "cost_sheet.json").read_text(encoding="utf-8")
    )
    cost_row = pd.DataFrame([{
        "id": 1,
        "gross_margin_on_goods": cost_sheet["gross_margin_on_goods"],
        "packaging_cost_per_order": cost_sheet["packaging_cost_per_order"],
        "night_store_cost_per_store_per_night_inr":
            cost_sheet["night_store_cost_per_store_per_night_inr"],
        "notes": cost_sheet["notes"],
    }])
    cost_row.to_sql("cost_sheet", connection, if_exists="append", index=False)

    metadata = read_raw_metadata()
    cleaned_orders = pd.read_csv(PROCESSED / "orders.csv")
    metadata_rows = [
        ("raw_row_count", metadata["raw_row_count"]),
        ("exact_duplicate_extra_rows", metadata["exact_duplicate_extra"]),
        ("duplicate_order_id_extra_rows", metadata["duplicate_order_id_extra"]),
        ("duplicate_order_rows_removed", metadata["duplicate_order_rows_removed"]),
        ("raw_utc_timestamp_rows", metadata["raw_utc_timestamp_rows"]),
        ("cleaned_order_row_count", len(cleaned_orders)),
    ]
    pd.DataFrame(metadata_rows, columns=["metric", "value"]).to_sql(
        "cleaning_metadata", connection, if_exists="append", index=False
    )
    connection.commit()
    return connection


def verify_import(connection: sqlite3.Connection) -> dict[str, dict[str, int]]:
    """Verify source and imported row counts and key integrity."""
    counts: dict[str, dict[str, int]] = {}
    for csv_name in CSV_TABLES:
        source_count = len(pd.read_csv(PROCESSED / f"{csv_name}.csv"))
        imported_count = connection.execute(
            f'SELECT COUNT(*) FROM "{CSV_TABLES[csv_name]}"'
        ).fetchone()[0]
        counts[csv_name] = {
            "source": source_count,
            "imported": imported_count,
        }
        if source_count != imported_count:
            raise AssertionError(
                f"Import mismatch for {csv_name}: {source_count} != {imported_count}"
            )

    fk_errors = connection.execute("PRAGMA foreign_key_check").fetchall()
    if fk_errors:
        raise AssertionError(f"Foreign-key violations: {fk_errors[:10]}")
    orphan_orders = connection.execute(
        """
        SELECT COUNT(*)
        FROM orders o
        LEFT JOIN customers c ON c.customer_id = o.customer_id
        LEFT JOIN stores s ON s.store_id = o.store_id
        LEFT JOIN riders r ON r.rider_id = o.rider_id
        WHERE c.customer_id IS NULL
           OR s.store_id IS NULL
           OR r.rider_id IS NULL
        """
    ).fetchone()[0]
    if orphan_orders:
        raise AssertionError(f"Unmatched order relationships: {orphan_orders}")

    test_rows = connection.execute(
        "SELECT COUNT(*) FROM orders WHERE is_test = 1"
    ).fetchone()[0]
    duplicate_ids = connection.execute(
        "SELECT COUNT(*) FROM (SELECT order_id FROM orders GROUP BY order_id HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    if test_rows or duplicate_ids:
        raise AssertionError(
            f"Cleaned validation failed: test rows={test_rows}, duplicate IDs={duplicate_ids}"
        )
    return counts


def parse_business_queries() -> dict[str, str]:
    """Parse named SQL sections from the business question file."""
    text = BUSINESS_SQL.read_text(encoding="utf-8")
    marker = re.compile(
        r"-- @query:\s*(?P<name>[A-Za-z0-9_]+)\s*\n(?P<body>.*?)"
        r"(?:\n(?=-- @query:)|\Z)",
        re.DOTALL,
    )
    queries = {}
    for match in marker.finditer(text):
        query = match.group("body").strip()
        query = re.sub(r"--[^\n]*\n?", "", query).strip()
        queries[match.group("name")] = query
    return queries


def execute_and_export(
    connection: sqlite3.Connection,
) -> tuple[dict[str, pd.DataFrame], dict[str, str]]:
    """Execute named SQL sections and export each result to CSV."""
    ANALYSIS_OUTPUT.mkdir(parents=True, exist_ok=True)
    results = {}
    raw_queries = {}
    for name, query in parse_business_queries().items():
        frame = pd.read_sql_query(query, connection)
        frame.to_csv(ANALYSIS_OUTPUT / f"{name}.csv", index=False)
        results[name] = frame

        body_marker = re.search(
            rf"-- @query:\s*{re.escape(name)}\s*\n(.*?)(?=\n-- @query:|\Z)",
            BUSINESS_SQL.read_text(encoding="utf-8"),
            re.DOTALL,
        )
        if body_marker:
            raw_queries[name] = body_marker.group(1).strip()
    return results, raw_queries


def format_dataframe(frame: pd.DataFrame) -> str:
    if frame.empty:
        return "_No rows returned._"
    if len(frame.columns) == 1:
        value = frame.iloc[0, 0]
        return f"`{value:,}`" if isinstance(value, (int, float)) else f"`{value}`"
    headers = [str(column) for column in frame.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for _, row in frame.iterrows():
        rendered = []
        for value in row.tolist():
            if pd.isna(value):
                rendered.append("")
            elif isinstance(value, (int, float)):
                rendered.append(str(value))
            else:
                rendered.append(str(value))
        lines.append("| " + " | ".join(rendered) + " |")
    return "\n".join(lines)


def write_report(
    results: dict[str, pd.DataFrame],
    raw_queries: dict[str, str],
    import_counts: dict[str, dict[str, int]],
) -> None:
    """Generate the business analysis report with SQL and actual results."""
    interpretations = {
        "q01_delivered_orders":
            "This counts the cleaned `DELIVERED` order rows across all 16 weeks.",
        "q02_net_gmv_by_city":
            "Net GMV sums delivered positive GMV and refunded negative GMV since launch, grouped and ranked by city.",
        "q03_night_order_share":
            "The denominator is delivered orders since launch. The hour is read from the IST timestamp in 00:00–03:59.",
        "q04_average_gmv":
            "The average is over cleaned delivered GMV, with cancelled and refunded rows excluded.",
        "q05_on_time_percentage":
            "An order is on time when `delivered_minutes <= promised_minutes`; only delivered rows with both values present are included.",
        "q06_contribution_margin":
            "Net revenue is 22% of (GMV - discount) plus delivery fee. Rider cost varies by IST hour and packaging is INR 7. The allocated night-store cost uses all launch-period nights for all 16 night-enabled stores, divided across delivered night orders. This includes zero-order store-nights in the fixed-cost numerator.",
        "q07_negative_city_margin":
            "The city with the lowest night contribution margin subtracts that city’s night-enabled store-night cost, allocated over its delivered night orders.",
        "q08_night_repeat_rate":
            "The numerator consists of customers with at least two distinct delivered night order IDs; the denominator is every customer with at least one delivered night order.",
        "q09_refund_rate":
            "Refunded GMV is the absolute value of refunded negative GMV. The denominator is delivered GMV. It is reported separately for 00:00–03:59 night versus day.",
        "q10_duplicate_rows_removed":
            "The result is the 3,702 extra repeated order-ID rows removed through exact and verified normalized duplicate handling.",
        "q11_raw_utc_timestamp_rows":
            "The result counts raw Z-suffixed UTC-stamped rows in `legacy_pos`, read from the original archive for this raw-format question.",
        "q12_experiment":
            "Night orders are counted per assigned customer for delivered orders since launch. Lift is free delivery relative to control.",
    }

    count_table = "\n".join(
        f"| `{name}.csv` | {counts['source']:,} | {counts['imported']:,} |"
        for name, counts in import_counts.items()
    )

    sections = []
    question_names = [
        "q01_delivered_orders",
        "q02_net_gmv_by_city",
        "q03_night_order_share",
        "q04_average_gmv",
        "q05_on_time_percentage",
        "q06_contribution_margin",
        "q07_negative_city_margin",
        "q08_night_repeat_rate",
        "q09_refund_rate",
        "q10_duplicate_rows_removed",
        "q11_raw_utc_timestamp_rows",
        "q12_experiment",
    ]
    for name in question_names:
        sql = raw_queries[name]
        question_number = int(name.split("_")[0][1:])
        sections.append(
            f"""## {question_number}. {name[4:].replace('_', ' ').title()}

### SQL

```sql
{sql}
```

### Actual result

{format_dataframe(results[name])}

### Interpretation

{interpretations[name]}

Output: [`{name}.csv`](../../data/processed/analysis_outputs/{name}.csv)
"""
        )

    report = f"""# Zippto Night Owl — Phase 3: SQL Business Analysis

## Scope and source

This report answers the 12 questions from `questions.md` using the cleaned
tables in `data/processed/`. The SQLite database is
`data/zippto_night_owl.db`. The original archive was used only for questions
10 and 11, which explicitly ask for raw duplicate and UTC-stamp counts.

## Definitions

- Night: IST hour 00:00–03:59 (inclusive).
- Everything else is day.
- Since launch: `created_at` date on or after 28 September 2026.
- Delivered-only denominator and numerator rules are used for questions 1,
  3, 4, 5, 6, 7, 8, and 12.
- Refund rows remain negative; refunds are included in net GMV and separate
  refund-rate calculations. Cancelled rows are excluded from order business
  metrics.

## SQLite import verification

| Cleaned source | Source rows | Imported rows |
|---|---:|---:|
{count_table}

All import counts match. Foreign-key checks passed, no orphan order references
remain, no test rows remain, and no duplicate order IDs remain.

""" + "\n".join(sections) + """
## Assumptions and edge cases

- Refund GMV is negative in the cleaned order table. Net GMV therefore adds
  refunded GMV directly; refund rate uses absolute refunded GMV as the
  numerator and delivered GMV as the denominator.
- Repeated refund/order representations were already normalized in Phase 2.
  The SQL uses cleaned refund rows and does not strip `-R` IDs again.
- Missing `delivered_minutes` and `promo_code` are left as null. Only delivered
  rows with both delivered and promised minutes are used for on-time percent.
- Store-night cost is estimated at all night-enabled store-nights since launch
  through the last delivered order date. It is not a row-level rate or a
  substitute for observed store-night costs.
- Q10 is derived from raw repeated-ID extra rows (3,702), while Q11 is derived
  from raw Z-suffixed timestamps (102,224). These two raw metadata questions
  are intentionally not recalculated from cleaned-only order counts.

## Validation

The named SQL queries were executed against SQLite and exported to
`data/processed/analysis_outputs/`. Row counts, refund signs, foreign keys,
duplicate IDs, test rows, and source/import counts were checked in the database
creation script.

No business dashboard or Phase 4 analysis is included.
"""
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(report, encoding="utf-8")


def cross_validate(connection: sqlite3.Connection, results: dict[str, pd.DataFrame]) -> None:
    """Perform independent scalar checks for critical SQL answers."""
    q1_sql = int(connection.execute(
        "SELECT COUNT(*) FROM orders WHERE status='DELIVERED'"
    ).fetchone()[0])
    q1_csv = int(results["q01_delivered_orders"].iloc[0, 0])
    if q1_sql != q1_csv:
        raise AssertionError("Q1 SQL/Pandas result mismatch.")

    q11 = int(results["q11_raw_utc_timestamp_rows"].iloc[0, 0])
    if q11 != read_raw_metadata()["raw_utc_timestamp_rows"]:
        raise AssertionError("Q11 raw UTC count mismatch.")

    refund_count = int(connection.execute(
        "SELECT COUNT(*) FROM orders WHERE status='REFUNDED'"
    ).fetchone()[0])
    if refund_count != 10005:
        raise AssertionError(f"Unexpected cleaned refund count: {refund_count}")
    negative_refunds = int(connection.execute(
        "SELECT COUNT(*) FROM orders WHERE status='REFUNDED' AND gmv >= 0"
    ).fetchone()[0])
    if negative_refunds:
        raise AssertionError("Refund rows with non-negative GMV remain.")


def main() -> None:
    connection = create_database()
    try:
        counts = verify_import(connection)
        results, raw_queries = execute_and_export(connection)
        cross_validate(connection, results)
        write_report(results, raw_queries, counts)

        print("SQLite database:", DATABASE)
        print("Import row counts:")
        for name, values in counts.items():
            print(f"  {name}: source={values['source']:,}, imported={values['imported']:,}")
        print("\nBusiness question results:")
        for name, frame in results.items():
            print(f"\n{name}")
            print(frame.to_string(index=False))
        print(f"\nReport: {REPORT}")
        print(f"Analysis outputs: {ANALYSIS_OUTPUT}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
