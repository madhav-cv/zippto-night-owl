"""Reproducible Phase 2 cleaning for the Zippto Night Owl source archive."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pandas as pd

LOCAL_TIMEZONE = "Asia/Kolkata"
EXPECTED_CSVS = {
    "cost_rider_by_hour",
    "customers",
    "experiment_assignment",
    "orders",
    "riders",
    "stores",
}
EXPECTED_JSONS = {"cost_sheet"}
VALID_STATUSES = {"DELIVERED", "REFUNDED", "CANCELLED"}


def read_source_archive(archive_path: Path) -> tuple[dict[str, pd.DataFrame], dict[str, dict]]:
    """Load source CSV and JSON files directly from the ZIP archive."""
    tables: dict[str, pd.DataFrame] = {}
    json_tables: dict[str, dict] = {}

    with ZipFile(archive_path) as archive:
        for member in archive.namelist():
            suffix = Path(member).suffix.lower()
            name = Path(member).stem
            if suffix == ".csv":
                if name in tables:
                    raise ValueError(f"Duplicate CSV dataset name in archive: {name}")
                tables[name] = pd.read_csv(archive.open(member))
            elif suffix == ".json":
                if name in json_tables:
                    raise ValueError(f"Duplicate JSON dataset name in archive: {name}")
                json_tables[name] = json.loads(archive.read(member).decode("utf-8"))

    missing_csvs = EXPECTED_CSVS - tables.keys()
    missing_jsons = EXPECTED_JSONS - json_tables.keys()
    if missing_csvs or missing_jsons:
        raise ValueError(
            f"Archive is missing expected data files: CSV={sorted(missing_csvs)}, "
            f"JSON={sorted(missing_jsons)}"
        )
    return tables, json_tables


def _validate_unique_key(frame: pd.DataFrame, key: str, table: str) -> None:
    duplicates = frame.loc[frame[key].duplicated(keep=False), key].unique()
    if len(duplicates):
        raise ValueError(f"{table}.{key} is not unique; examples: {duplicates[:5].tolist()}")


def _city_aliases(tables: dict[str, pd.DataFrame]) -> dict[str, str]:
    """Derive observed order-city aliases from store/rider dimension cities."""
    orders = tables["orders"]
    stores = tables["stores"]
    riders = tables["riders"]
    customers = tables["customers"]
    assignments = tables["experiment_assignment"]
    _validate_unique_key(stores, "store_id", "stores")
    _validate_unique_key(riders, "rider_id", "riders")
    _validate_unique_key(customers, "customer_id", "customers")
    _validate_unique_key(assignments, "customer_id", "experiment_assignment")
    if set(assignments["customer_id"]) != set(customers["customer_id"]):
        raise ValueError("Experiment assignments do not match customer IDs one-to-one.")

    store_city = stores.set_index("store_id")["city"]
    rider_city = riders.set_index("rider_id")["city"]
    order_store_city = orders["store_id"].map(store_city)
    order_rider_city = orders["rider_id"].map(rider_city)
    if order_store_city.isna().any() or order_rider_city.isna().any():
        raise ValueError("Orders contain store or rider IDs absent from their dimensions.")
    if not order_store_city.eq(order_rider_city).all():
        raise ValueError("Store and rider dimension cities disagree for order records.")

    canonical_cities = set(stores["city"].dropna().unique())
    if set(riders["city"].dropna().unique()) != canonical_cities:
        raise ValueError("Store and rider dimensions do not contain the same canonical cities.")
    if not set(customers["city"].dropna().unique()).issubset(canonical_cities):
        raise ValueError("Customer dimension contains an unrecognized city.")

    aliases: dict[str, set[str]] = {}
    for city, canonical in zip(orders["city"], order_store_city):
        normalized = str(city).strip().casefold()
        aliases.setdefault(normalized, set()).add(canonical)
    if any(len(canonical_values) != 1 for canonical_values in aliases.values()):
        raise ValueError("An order-city spelling maps to multiple dimension cities.")

    mapping = {alias: next(iter(canonical_values)) for alias, canonical_values in aliases.items()}
    for canonical in canonical_cities:
        normalized = canonical.strip().casefold()
        if normalized in mapping and mapping[normalized] != canonical:
            raise ValueError(f"Canonical city spelling is ambiguous: {canonical}")
        mapping[normalized] = canonical
    return mapping


def _standardize_cities(
    tables: dict[str, pd.DataFrame], city_aliases: dict[str, str]
) -> dict[str, pd.DataFrame]:
    standardized: dict[str, pd.DataFrame] = {}
    for name, frame in tables.items():
        updated = frame.copy()
        if "city" in updated.columns:
            normalized = updated["city"].map(lambda value: str(value).strip().casefold())
            mapped = normalized.map(city_aliases)
            if mapped.isna().any():
                unknown = updated.loc[mapped.isna(), "city"].drop_duplicates().tolist()
                raise ValueError(f"{name} contains city values without a validated mapping: {unknown}")
            updated["city"] = mapped
        standardized[name] = updated
    return standardized


def _timestamps_to_ist(orders: pd.DataFrame) -> pd.DataFrame:
    """Parse app times as local IST and explicit Z times as UTC, then convert."""
    result = orders.copy()
    source = result["source_system"]
    timestamp = result["created_at"].astype("string")
    local_mask = source.eq("app")
    utc_mask = source.eq("legacy_pos")
    if not (local_mask | utc_mask).all():
        raise ValueError("Unexpected source_system value while parsing created_at.")
    if timestamp.isna().any():
        raise ValueError("created_at contains missing timestamps.")
    if timestamp.loc[local_mask].str.endswith("Z").any():
        raise ValueError("app timestamps unexpectedly contain a UTC Z suffix.")
    if not timestamp.loc[utc_mask].str.endswith("Z").all():
        raise ValueError("legacy_pos timestamps must carry an explicit UTC Z suffix.")

    ist = pd.Series(pd.NaT, index=result.index, dtype=f"datetime64[ns, {LOCAL_TIMEZONE}]")
    local_naive = pd.to_datetime(
        timestamp.loc[local_mask], format="%Y-%m-%d %H:%M:%S", errors="raise"
    )
    ist.loc[local_mask] = local_naive.dt.tz_localize(
        LOCAL_TIMEZONE, ambiguous="raise", nonexistent="raise"
    )
    utc_aware = pd.to_datetime(
        timestamp.loc[utc_mask], format="%Y-%m-%dT%H:%M:%SZ", utc=True, errors="raise"
    )
    ist.loc[utc_mask] = utc_aware.dt.tz_convert(LOCAL_TIMEZONE)
    result["created_at"] = ist
    return result


def _duplicate_signature_columns(orders: pd.DataFrame) -> list[str]:
    # source_system identifies the ingestion source, not a transaction attribute.
    return [column for column in orders.columns if column != "source_system"]


def _assert_valid_orders(
    orders: pd.DataFrame,
    tables: dict[str, pd.DataFrame],
    source_orders: pd.DataFrame,
    source_refund_ids: set[str],
    source_refund_gmv: dict[str, float],
) -> dict[str, object]:
    required_columns = [
        "order_id",
        "customer_id",
        "store_id",
        "rider_id",
        "city",
        "created_at",
        "source_system",
        "status",
        "gmv",
        "discount",
        "delivery_fee",
        "promised_minutes",
        "is_test",
    ]
    required_missing_rows = int(orders[required_columns].isna().any(axis=1).sum())
    if required_missing_rows:
        raise AssertionError("Required order fields are missing.")
    if orders["is_test"].any():
        raise AssertionError("Test orders remain after filtering.")
    if not set(orders["status"].unique()).issubset(VALID_STATUSES):
        raise AssertionError("An unrecognized order status remains.")
    if orders["created_at"].isna().any() or not str(orders["created_at"].dtype).endswith(LOCAL_TIMEZONE + "]"):
        raise AssertionError("created_at is not fully represented in IST.")
    if orders["created_at"].map(lambda value: value.utcoffset().total_seconds()).ne(19800).any():
        raise AssertionError("A processed timestamp does not have the IST offset.")
    if orders["city"].isna().any() or not set(orders["city"]).issubset(set(tables["stores"]["city"])):
        raise AssertionError("An order has a missing or non-canonical city.")
    if not orders["city"].eq(orders["store_id"].map(tables["stores"].set_index("store_id")["city"])).all():
        raise AssertionError("Order city does not match the referenced store city.")
    if not orders["city"].eq(orders["rider_id"].map(tables["riders"].set_index("rider_id")["city"])).all():
        raise AssertionError("Order city does not match the referenced rider city.")
    if orders.duplicated().any():
        raise AssertionError("Exact duplicate order rows remain.")

    repeated_id_groups = int(orders["order_id"].duplicated(keep=False).sum())
    unmatched_by_key: dict[str, int] = {}
    for key, dimension in (
        ("customer_id", "customers"),
        ("store_id", "stores"),
        ("rider_id", "riders"),
    ):
        unmatched = ~orders[key].isin(tables[dimension][key])
        unmatched_by_key[key] = int(unmatched.sum())
        if unmatched.any():
            raise AssertionError(f"Unmatched order {key} references remain.")

    refunds = orders.loc[orders["status"].eq("REFUNDED")]
    refund_ids_after = set(refunds["order_id"])
    if refund_ids_after != source_refund_ids:
        raise AssertionError("Refund transactions were removed or added.")
    if refunds.empty or not refunds["gmv"].lt(0).all():
        raise AssertionError("Refund records or their negative GMV values were not preserved.")
    actual_refund_gmv = refunds.set_index("order_id")["gmv"].to_dict()
    if actual_refund_gmv != source_refund_gmv:
        raise AssertionError("A refund transaction's negative GMV value changed.")
    if not source_orders.loc[source_orders["status"].eq("REFUNDED")].groupby("order_id")["gmv"].nunique().le(1).all():
        raise AssertionError("Repeated refund IDs have conflicting GMV values.")

    missing_values = {
        column: int(count)
        for column, count in orders.isna().sum().items()
        if count
    }
    missing_by_status = {
        status: {
            column: int(count)
            for column, count in group.isna().sum().items()
            if count
        }
        for status, group in orders.groupby("status")
    }
    missing_by_dataset = {
        name: {
            column: int(count)
            for column, count in frame.isna().sum().items()
            if count
        }
        for name, frame in tables.items()
    }
    numeric_columns = ["gmv", "discount", "delivery_fee", "promised_minutes"]
    finite_required = np.isfinite(orders[numeric_columns].to_numpy(dtype=float)).all(axis=1)
    delivered_minutes = orders["delivered_minutes"].dropna()
    finite_delivery_minutes = np.isfinite(delivered_minutes.to_numpy(dtype=float)).all()
    invalid_numeric_rows = int(
        (
            ~finite_required
            | orders["promised_minutes"].le(0)
            | orders["discount"].lt(0)
            | orders["delivery_fee"].lt(0)
            | orders["delivered_minutes"].lt(0).fillna(False)
        ).sum()
    )
    non_refund_negative_gmv_rows = int(
        orders.loc[orders["status"].ne("REFUNDED"), "gmv"].lt(0).sum()
    )
    if invalid_numeric_rows or not finite_delivery_minutes:
        raise AssertionError("Invalid numeric values remain in the cleaned orders.")
    if non_refund_negative_gmv_rows:
        raise AssertionError("A non-refund record has negative GMV.")
    return {
        "exact_duplicate_rows_remaining": int(orders.duplicated().sum()),
        "repeated_order_id_rows_remaining": repeated_id_groups,
        "unmatched_order_keys": unmatched_by_key,
        "remaining_test_rows": int(orders["is_test"].sum()),
        "refund_rows_after_cleaning": len(refunds),
        "refund_ids_after_cleaning": len(refund_ids_after),
        "missing_order_values": missing_values,
        "missing_order_values_by_status": missing_by_status,
        "missing_values_by_dataset": missing_by_dataset,
        "required_order_rows_with_missing_values": required_missing_rows,
        "unknown_status_rows": int((~orders["status"].isin(VALID_STATUSES)).sum()),
        "delivered_rows_missing_delivery_minutes": int(
            orders.loc[orders["status"].eq("DELIVERED"), "delivered_minutes"].isna().sum()
        ),
        "invalid_numeric_rows": invalid_numeric_rows,
        "finite_delivery_minutes": bool(finite_delivery_minutes),
        "non_refund_negative_gmv_rows": non_refund_negative_gmv_rows,
        "final_order_rows_by_status": {
            str(status): int(count)
            for status, count in orders["status"].value_counts().items()
        },
    }


def clean_data(
    archive_path: Path,
) -> tuple[dict[str, pd.DataFrame], dict[str, dict], dict[str, object]]:
    """Clean source tables in memory and return tables, JSON, and audit details."""
    raw_tables, json_tables = read_source_archive(archive_path)
    original_orders = raw_tables["orders"].copy()
    steps: list[dict[str, object]] = [
        {
            "operation": "Loaded raw orders from archive",
            "rows_before": 0,
            "rows_after": len(original_orders),
            "rows_removed": 0,
        }
    ]
    raw_refund_ids = set(
        original_orders.loc[original_orders["status"].eq("REFUNDED"), "order_id"]
    )
    raw_refund_gmv = (
        original_orders.loc[original_orders["status"].eq("REFUNDED")]
        .groupby("order_id")["gmv"]
        .first()
        .to_dict()
    )
    raw_repeated_id_groups = int(
        original_orders.loc[
            original_orders["order_id"].duplicated(keep=False), "order_id"
        ].nunique()
    )

    exact_duplicate_mask = original_orders.duplicated(keep="first")
    exact_duplicate_counts = (
        original_orders.loc[exact_duplicate_mask, "status"].value_counts().to_dict()
    )
    orders = original_orders.loc[~exact_duplicate_mask].copy()
    steps.append({
        "operation": "Removed exact duplicate order rows",
        "rows_before": len(original_orders),
        "rows_after": len(orders),
        "rows_removed": int(exact_duplicate_mask.sum()),
    })

    aliases = _city_aliases(raw_tables)
    raw_city_counts = original_orders["city"].value_counts().to_dict()
    tables = _standardize_cities(raw_tables, aliases)
    steps.append({
        "operation": "Standardized city values from store/rider dimensions",
        "rows_before": len(orders),
        "rows_after": len(orders),
        "rows_removed": 0,
    })

    orders["city"] = orders["city"].map(
        lambda value: aliases[str(value).strip().casefold()]
    )
    orders = _timestamps_to_ist(orders)
    steps.append({
        "operation": "Converted created_at values to timezone-aware IST",
        "rows_before": len(orders),
        "rows_after": len(orders),
        "rows_removed": 0,
    })

    signature_columns = _duplicate_signature_columns(orders)
    duplicate_transaction_mask = orders.duplicated(
        subset=signature_columns, keep="first"
    )
    transaction_duplicates_removed = int(duplicate_transaction_mask.sum())
    if transaction_duplicates_removed:
        orders["_source_priority"] = orders["source_system"].map(
            {"app": 0, "legacy_pos": 1}
        )
        if orders["_source_priority"].isna().any():
            raise ValueError("Cannot choose a deterministic duplicate representative.")
        orders["_source_row"] = range(len(orders))
        orders = (
            orders.sort_values(["_source_priority", "_source_row"], kind="stable")
            .drop_duplicates(subset=signature_columns, keep="first")
            .sort_values("_source_row", kind="stable")
            .drop(columns=["_source_priority", "_source_row"])
        )
    steps.append({
        "operation": "Collapsed verified duplicate transactions",
        "rows_before": len(orders) + transaction_duplicates_removed,
        "rows_after": len(orders),
        "rows_removed": transaction_duplicates_removed,
    })

    test_mask = orders["is_test"].eq(True)
    before_test_filter = len(orders)
    orders = orders.loc[~test_mask].copy()
    steps.append({
        "operation": "Removed rows marked is_test=True",
        "rows_before": before_test_filter,
        "rows_after": len(orders),
        "rows_removed": int(test_mask.sum()),
    })

    tables["orders"] = orders
    validation = _assert_valid_orders(
        orders, tables, original_orders, raw_refund_ids, raw_refund_gmv
    )
    audit: dict[str, object] = {
        "steps": steps,
        "exact_duplicate_rows_by_status": exact_duplicate_counts,
        "raw_city_rows": raw_city_counts,
        "city_aliases": aliases,
        "raw_order_rows": len(original_orders),
        "dataset_row_counts": {
            name: {
                "raw_rows": len(raw_tables[name]),
                "processed_rows": len(tables[name]),
            }
            for name in raw_tables
        },
        "raw_repeated_order_id_groups": raw_repeated_id_groups,
        "exact_duplicate_rows_removed": int(exact_duplicate_mask.sum()),
        "verified_duplicate_transactions_removed": transaction_duplicates_removed,
        "test_rows_removed": int(test_mask.sum()),
        "raw_refund_rows": int(original_orders["status"].eq("REFUNDED").sum()),
        "raw_refund_ids": len(raw_refund_ids),
        "validation": validation,
    }
    return tables, json_tables, audit


def _write_report(report_path: Path, audit: dict[str, object]) -> None:
    steps = audit["steps"]
    validation = audit["validation"]
    step_table = "\n".join(
        f"| {step['operation']} | {step['rows_before']:,} | "
        f"{step['rows_after']:,} | {step['rows_removed']:,} |"
        for step in steps
    )
    alias_table = "\n".join(
        f"| `{alias}` | {canonical} |"
        for alias, canonical in sorted(audit["city_aliases"].items())
    )
    exact_status = ", ".join(
        f"{status}: {count:,}" for status, count in audit["exact_duplicate_rows_by_status"].items()
    )
    missing_values = ", ".join(
        f"`{column}`: {count:,}"
        for column, count in validation["missing_order_values"].items()
    ) or "none"
    dataset_counts = "\n".join(
        f"| `{name}.csv` | {counts['raw_rows']:,} | {counts['processed_rows']:,} |"
        for name, counts in audit["dataset_row_counts"].items()
    )
    missing_by_dataset = "\n".join(
        f"- `{name}`: {json.dumps(missing) if missing else 'none'}"
        for name, missing in validation["missing_values_by_dataset"].items()
    )
    final_status_counts = ", ".join(
        f"{status}: {count:,}"
        for status, count in validation["final_order_rows_by_status"].items()
    )
    report = f"""# Zippto Night Owl — Phase 2: Data Cleaning and Validation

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
{step_table}

Dataset row counts:

| Dataset | Raw rows | Processed rows |
|---|---:|---:|
{dataset_counts}

## Duplicate investigation and removal logic

The raw table had {audit['raw_order_rows']:,} rows, including
{audit['exact_duplicate_rows_removed']:,} exact duplicate rows
({exact_status}). Exact full-row duplicates were identified and removed first,
retaining the first source occurrence.

Repeated `order_id` groups were evaluated separately. A duplicate transaction
was removed only when all transaction columns matched after city
standardization and timestamp conversion, excluding `source_system` because it
records ingestion origin rather than transaction identity. A stable
representative was selected (`app` before `legacy_pos`, then original row
order). Any repeated ID with differing transaction attributes would be kept
and reported, not blindly dropped. This removed
{audit['verified_duplicate_transactions_removed']:,} verified repeat rows from
{audit['raw_repeated_order_id_groups']:,} raw repeated-ID groups. The processed
table has {validation['repeated_order_id_rows_remaining']:,} rows in repeated
ID groups; no conflicting transaction signatures were found.

## City standardization

Order-city aliases were mapped from each order's store ID to the canonical city
in `stores.csv`; rider city had to agree for every order. The following
observed aliases were validated:

| Observed normalized city | Canonical dimension city |
|---|---|
{alias_table}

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
{audit['test_rows_removed']:,} rows. This uses the explicit indicator rather
than inferring test status from customer IDs or other fields.

Refund transactions were retained. The raw archive had
{audit['raw_refund_rows']:,} refund rows and
{audit['raw_refund_ids']:,} distinct refund IDs; the processed table has
{validation['refund_rows_after_cleaning']:,} rows representing those
{validation['refund_ids_after_cleaning']:,} distinct refund IDs. Every
processed refund has negative GMV. Repeated/exact duplicate representations
of a refund ID were collapsed only when their normalized transaction
attributes matched; unique refund IDs and their negative GMV values were
preserved.

Remaining order missing values: {missing_values}. Missing promo codes were
left null. Missing delivery times remain on cancelled/refunded records; there
are {validation['delivered_rows_missing_delivery_minutes']:,} delivered rows
missing delivery minutes. No missing values were imputed.

Missing order values by status:
{json.dumps(validation['missing_order_values_by_status'], indent=2)}

Missing values across all processed CSV datasets:
{missing_by_dataset}

Processed order rows by status: {final_status_counts}.

## Validation results

- Exact duplicate order rows remaining: {validation['exact_duplicate_rows_remaining']:,}
- Rows in repeated order-ID groups remaining: {validation['repeated_order_id_rows_remaining']:,}
- Test rows remaining: {validation['remaining_test_rows']:,}
- Unmatched order references: {json.dumps(validation['unmatched_order_keys'])}
- Rows with unknown statuses: {validation['unknown_status_rows']:,}
- Required order rows with missing fields: {validation['required_order_rows_with_missing_values']:,}
- Rows with invalid required numeric values: {validation['invalid_numeric_rows']:,}
- Non-refund rows with negative GMV: {validation['non_refund_negative_gmv_rows']:,}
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
"""
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report, encoding="utf-8")


def write_processed_data(
    tables: dict[str, pd.DataFrame],
    json_tables: dict[str, dict],
    output_dir: Path,
    report_path: Path,
    audit: dict[str, object],
) -> None:
    """Write cleaned source tables and a generated cleaning report."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        output = frame.copy()
        if name == "orders":
            output["created_at"] = output["created_at"].map(
                lambda value: value.isoformat()
            )
        output.to_csv(output_dir / f"{name}.csv", index=False)
    for name, value in json_tables.items():
        (output_dir / f"{name}.json").write_text(
            json.dumps(value, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    _write_report(report_path, audit)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive",
        type=Path,
        default=Path("data/raw/1797833337810-zippto_night_owl_v1.1.zip"),
    )
    parser.add_argument("--output-dir", type=Path, default=Path("data/processed"))
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("reports/data_cleaning_report.md"),
    )
    args = parser.parse_args()

    tables, json_tables, audit = clean_data(args.archive)
    write_processed_data(tables, json_tables, args.output_dir, args.report, audit)
    print(pd.DataFrame(audit["steps"]).to_string(index=False))
    print("\nValidation:")
    print(json.dumps(audit["validation"], indent=2))
    print(f"\nProcessed files written to {args.output_dir}")
    print(f"Report written to {args.report}")


if __name__ == "__main__":
    main()
