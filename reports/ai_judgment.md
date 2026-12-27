# AI Judgment — Zippto Night Owl

**Case study:** Are Late-Night Orders Making or Losing Money?  
**Audience:** CFO and business analysis stakeholders

## Where AI was used

GitHub Copilot was used as an analysis and implementation assistant for:

- **Data exploration:** reviewing the raw archive, identifying schema and data-quality
  issues, and structuring the Phase 1 pandas/SQL checks.
- **Coding:** drafting and refining Python workflows for cleaning
  (`src/data_cleaning.py`), SQLite and SQL analysis
  (`src/create_database.py`), experiment analysis
  (`src/experiment_analysis.py`), and Power BI preparation
  (`src/prepare_powerbi.py`).
- **SQL and business analysis:** developing the 12 business queries, exporting
  results, and explaining the night/day margin, refund, city, repeat, and
  experiment findings.
- **Documentation:** producing the data-quality, cleaning, business-analysis,
  experiment, CFO-memo, and dashboard-support content.

AI assistance was iterative support, not the decision-maker. The project files
do not provide a line-by-line provenance record for every artifact, so this
report does not claim that Copilot independently authored or validated every
line. Outputs remain subject to human review.

## Human verification

The project contains multiple reviewable checks that a human can and should
retain as approval evidence:

- **Python and notebooks:** pandas was used to inspect raw data, build cleaned
  tables, calculate experiment results, and run independent numeric checks.
  Notebooks record assignment balance, customer-level outcomes, and
  independent experiment cross-checks.
- **SQL and SQLite:** the cleaned database was imported and checked for source/import
  counts, foreign keys, orphan references, duplicate IDs, test rows, refund
  signs, and unknown statuses. The SQL report states that all import counts
  matched and validation passed.
- **Cross-checks:** the database workflow independently checked delivered-order
  and raw UTC counts, cleaned refund counts, negative refund GMV, and
  SQL/Pandas consistency. The Power BI preparation workflow compared exports
  against the SQL/experiment outputs.
- **Experiment validation:** assignment was checked for 42,000 unique customers,
  one-to-one customer coverage, city/sign-up balance, intent-to-treat handling,
  and zero-order users. The original cost sheet was also cross-checked against
  the database cost values.

These checks improve confidence in the implementation and numerical consistency, but they do not independently prove that every analytical assumption is appropriate. They
do not replace review of whether cleaning rules, the cost definition, or the
business assumptions are appropriate.

## AI limitations and risks

- **Hallucinated results:** AI can invent unsupported numbers or explain an
  output that is not in the source. Final figures must therefore come from
  executed SQL/Python outputs, not generated narratives.
- **Incorrect assumptions:** the night window, launch date, refund sign,
  duplicate grain, timezone interpretation, and fixed-cost allocation are
  material decisions. The project applies 00:00–03:59 IST and allocates an
  estimated fixed night-store cost across delivered night orders.
- **Data-quality risk:** raw city aliases, mixed app/legacy timestamps,
  duplicate transaction representations, test rows, and missing optional fields
  required explicit cleaning. Different duplicate or refund rules could change
  the conclusions.
- **Misleading correlations:** repeat behavior and experiment lift describe
  association or an observed assignment contrast, not guaranteed causal profit.
- **Statistical misinterpretation:** the experiment outcome is overdispersed
  and lacks compliance/exposure data. Welch, bootstrap, permutation, and
  subgroup results must not be presented as formal count-model treatment effects
  or as proof of arm-specific profitability.
- **Over-reliance on AI code:** generated code can execute successfully while
  containing a subtle denominator, join, sign, or scope error. Assertions,
  independently calculated outputs, and human approval remain necessary.

## Business judgment

The free-delivery experiment increased night orders per assigned user from
**0.6501 to 0.7467**, a **14.85% lift**. It is evidence of higher night-order frequency in the treatment group, but it does not establish that free delivery caused an improvement in contribution margin or overall profitability.

Overall night contribution is **-₹21.52 per delivered night order**, versus
**₹97.17 per day order**. Hyderabad is the weakest city at **-₹52.14 per night
order**. The experiment report further warns that the fixed cost has not been
separately observed or allocated to an experiment arm and does not establish
a causal margin outcome.

Accordingly, frequency lift alone should not trigger permanent free delivery
or night expansion. Incremental contribution, refunds, rider and packaging costs,
store utilization, and fixed-cost allocation must be considered together.

## Responsible use

- Do not expose customer IDs or other personal fields in dashboards or
  presentations; use aggregation and controlled access.
- Use customer-level data only for approved analysis and separate experimental
  assignment logic from operational order filters.
- Preserve source data and cleaning provenance. Report excluded test orders,
  refund signs, missing values, allocation assumptions, and denominator rules.
- Present confidence intervals and known limitations rather than causal or
  guaranteed-profit claims.
- Keep AI-assisted analysis reviewable: execute version-controlled code,
  show data sources and queries, retain validation outputs, and require
  named human approval for material decisions. AI-generated outputs must never be treated as final business decisions. A human analyst remains accountable for validating the evidence, interpreting results, and communicating limitations.

## Final decision

**CFO approval is required** for:

1. Pausing or materially reducing night operations, especially in loss-making
   cities.
2. Opening or closing night-enabled stores or changing fixed-cost commitments.
3. Making free delivery permanent or widening it beyond controlled pilots.
4. Approving city-level budgets, margin targets, rider-cost changes, or pricing
   and promotion actions.

These decisions require human approval because they affect cash, staffing,
customer commitments, and strategic capacity. The evidence supports a controlled
trial and 30-day review—not a scale-up based on demand lift alone. The CFO
should authorize expansion only after an approved city-level break-even case
demonstrates positive incremental contribution and controls refund risk.
