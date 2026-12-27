# Zippto Night Owl: Are Late-Night Orders Making or Losing Money?

## Project overview

Zippto Night Owl is an end-to-end data analysis case study evaluating the economics
of late-night delivery after launch on 28 September 2026. The project combines
raw-data assessment, cleaning, SQL analysis, statistical experiment analysis,
Power BI preparation, and CFO-facing reporting.

The central business problem is whether night demand creates enough contribution
margin to justify dedicated stores, rider capacity, and promotions. The analysis
shows strong retention and an increase in order frequency, but also negative
night contribution margin.

## Objectives and key business questions

The 12-question brief required the team to measure:

- Delivered order volume and net GMV by city
- Night-order share and night-versus-day average GMV
- On-time performance
- Contribution margin per night and day order
- The lowest-margin city
- Night repeat behavior
- Night and day refund rates
- Duplicate and UTC timestamp counts
- Free-delivery experiment lift per assigned customer

The primary analytical boundary is **00:00–03:59 IST** for night; all other hours
are day. “Since launch” begins 28 September 2026.

## Dataset and sources

The source archive is
[`data/raw/1797833337810-zippto_night_owl_v1.1.zip`](data/raw/1797833337810-zippto_night_owl_v1.1.zip).
It contains approximately 340,000 raw order records, along with customer, store, rider, experiment-assignment, and cost data.

- `orders.csv` — order, GMV, discount, delivery, status, refund, and timing fields
- `customers.csv` — customer-city and signup information
- `stores.csv` — store-city and night-enabled status
- `riders.csv` — rider-city information
- `experiment_assignment.csv` — customer-level free-delivery/control assignment
- `cost_sheet.json` — gross margin, packaging, and night-store cost assumptions
- `cost_rider_by_hour.csv` — rider cost by hour
- `README.md` and `questions.md` — original dataset and assignment instructions

Refund transactions are negative-GMV rows. Cancelled rows are excluded from order
business metrics, while delivered and refunded rows are handled according to the
definition of each question.

## Technology stack

- **Python** — reproducible cleaning and analysis workflows
- **Pandas** and **NumPy** — data transformation and validation
- **SQLite** — imported cleaned data and integrity checks
- **SQL** — the 12 business-question queries
- **SciPy** — experiment and statistical analysis
- **Jupyter** — exploration and executed analysis notebooks
- **Power BI** — dashboard specification and prepared model exports

## Project structure

```text
data/
  raw/                  Source ZIP
  processed/            Cleaned tables and Power BI exports
  zippto_night_owl.db   Cleaned SQLite database
notebooks/
  01_data_exploration.ipynb
  02_data_cleaning.ipynb
  04_experiment_analysis.ipynb
reports/                Data-quality and executive deliverables
sql/                    Schema and 12-question SQL
src/                    Reproducible Python workflows
dashboard/              Power BI report .pbix
requirements.txt        Python dependencies
```

## Data exploration and cleaning

Raw exploration identified duplicate order representations, city spelling variants,
mixed app/IST and legacy UTC timestamps, test orders, missing status-dependent
fields, and negative-GMV refund rows.

The cleaning workflow:

- Removes exact duplicate order rows and retains verified duplicate-transaction
  representatives deterministically
- Standardizes city aliases using store and rider dimension cities
- Converts legacy UTC timestamps to Asia/Kolkata and parses app timestamps as IST
- Removes rows explicitly marked as test rows
- Preserves distinct refund transactions and negative GMV values
- Leaves unavailable optional fields as null rather than imputing them
- Raises validation errors for missing dimensions, conflicting city mappings,
  unknown statuses, invalid required fields, or duplicate-key issues

The cleaned tables contain 335,647 order rows. Cleaning validation passed for
duplicates, test rows, foreign-key references, refund signs, and required fields.

## SQL business analysis

[`sql/business_questions.sql`](sql/business_questions.sql) contains the 12 assignment
queries. [`src/create_database.py`](src/create_database.py) creates the SQLite
database, executes the queries, exports CSV outputs, runs scalar cross-checks,
and writes [`reports/business_analysis_report.md`](reports/business_analysis_report.md).

Core deliverables include the query results in
[`data/processed/analysis_outputs/`](data/processed/analysis_outputs/) and the
SQLite database at [`data/zippto_night_owl.db`](data/zippto_night_owl.db).

## Experiment analysis

The free-delivery experiment assigned customers once to `free_delivery` or
`control`. Analysis was performed at the assigned-customer level and retained
users with zero night orders.

Primary findings:

- Free delivery: 0.7467 delivered night orders per assigned user
- Control: 0.6501 delivered night orders per assigned user
- Relative lift: **14.85%**
- Welch 95% confidence interval: approximately **[0.0670, 0.1262]** absolute
  lift
- City and signup-cohort results were also calculated as exploratory segments

The experiment used assignment balance checks, Welch and permutation tests,
bootstrap confidence intervals, and city/signup-cohort heterogeneity checks.
The count outcome is overdispersed, and the project explicitly does not present
the delivered-order contrast as a formal count-model treatment effect or
arm-specific realized profit.

**The 14.85% demand lift does not establish profitability.** It measures more
night orders per assigned user, while overall night contribution remains negative.

## Power BI dashboard

The prepared data model contains fact orders, customer/store/rider/date/hour
dimensions, experiment-level outputs, city profitability, refund, and hourly
performance tables.

The specification is in
[`data/processed/powerbi/powerbi_dashboard_spec.md`](data/processed/powerbi/powerbi_dashboard_spec.md).
It includes executive overview, night-versus-day economics, operational
performance, and experiment pages. The Power BI deliverable is
[`dashboard/Zippto_Night_Owl_Dashboard.pbix`](dashboard/Zippto_Night_Owl_Dashboard.pbix).

The dashboard should not present estimated contribution margin or experiment lift
as exact realized profit.

## Key findings

| Metric | Result |
|---|---:|
| Night contribution margin | **-₹21.52 per delivered order** |
| Day contribution margin | **₹97.17 per delivered order** |
| Night refund rate | **3.71%** |
| Day refund rate | **1.66%** |
| Free-delivery night-order frequency lift | **14.85%** |
| Hyderabad night margin | **-₹52.14 per night order** |
| Night repeat rate | **85.72%** |

The fixed night-store cost uses all night-enabled store-nights through the
launch period, including store-nights with no orders. Its total cost is allocated
only across delivered night orders for the margin calculation. This is an
estimated planning assumption, not an observed store-night cost or realized profit.

## Reports and deliverables

- [Data quality report](reports/data_quality_report.md)
- [Data cleaning report](reports/data_cleaning_report.md)
- [Business analysis report](reports/business_analysis_report.md)
- [Experiment analysis report](reports/experiment_analysis_report.md)
- [CFO memo](reports/cfo_memo.md)
- [AI judgment report](reports/ai_judgment.md)
- [Power BI dashboard specification](data/processed/powerbi/powerbi_dashboard_spec.md)
- [Power BI preparation report](data/processed/powerbi/powerbi_preparation_report.md)

## Environment setup

Run commands from the project root:

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

On macOS or Linux, activate the virtual environment with:

```bash
source .venv/bin/activate
```

Run the analysis in sequence:

```bash
python src/data_cleaning.py
python src/create_database.py
python src/experiment_analysis.py
python src/prepare_powerbi.py
```

Open the notebooks with:

```bash
jupyter notebook
```

The existing `dashboard/Zippto_Night_Owl_Dashboard.pbix` can be opened in
Power BI Desktop after refreshing or replacing the prepared exports if the
workspace paths differ.

## Limitations and assumptions

- Night is the 00:00–03:59 IST window; this differs from a raw 00:00–04:00
  representation in the assignment briefing but is implemented consistently
  using inclusive 03:59-hour logic.
- Margin uses the cost-sheet gross margin, delivery fee, rider cost by hour,
  packaging cost, and the fixed night-store cost assumption.
- Refund rate uses absolute refunded GMV divided by delivered GMV.
- Exact realized profit, refund timing/reasons, experiment-arm-specific fixed
  costs, treatment compliance, and some customer attributes are unavailable.
- City and signup-cohort findings are subject to limited sample and subgroup
  interpretation; they are exploratory rather than multiplicity-adjusted.

## Business recommendations

- Do not scale night operations or permanent free delivery solely from frequency
  lift.
- Pause broad expansion and require positive incremental unit economics by city.
- Prioritize cost and refund reviews in Hyderabad and Gurugram, where reported
  night margins are most negative.
- Keep free delivery as a controlled, capped pilot until incremental contribution
  margin and refund impact are measured.
- Require CFO and operational approval for store, staffing, pricing, promotion,
  and night-capacity decisions.
