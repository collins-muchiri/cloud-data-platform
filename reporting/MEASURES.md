# Power BI measures and reconciliation

Every dashboard number comes from exactly one dbt gold model — measures are
never redefined in the BI layer. Power BI connects to Athena (AWS profile) or
to the DuckDB warehouse file (local profile) and imports `fct_service_deliveries`,
`agg_monthly_performance` and `agg_region_summary`.

## Dashboard measures (DAX)

```dax
Events = COUNTROWS(fct_service_deliveries)

Beneficiaries Reached = SUM(fct_service_deliveries[beneficiaries_reached])

Beneficiaries Target = SUM(fct_service_deliveries[target_beneficiaries])

Gap to Target = SUM(fct_service_deliveries[gap_to_target])

Completion Rate =
    DIVIDE(
        CALCULATE(COUNTROWS(fct_service_deliveries), fct_service_deliveries[is_completed] = TRUE()),
        COUNTROWS(fct_service_deliveries)
    )

Avg Days to Complete = AVERAGE(fct_service_deliveries[days_to_complete_clean])
```

## Visuals to models

| Visual | Source model | Grain |
|---|---|---|
| KPI cards (Events, Reached, Completion Rate) | `fct_service_deliveries` | event |
| Region map / bar | `agg_region_summary` | region |
| Monthly trend line | `agg_monthly_performance` | month x region x service_type |
| Service mix donut | `fct_service_deliveries` | event |

## Reconciliation protocol

`reporting/reconciliation.sql` contains the SQL control queries. Before every
release, each DAX number is compared to its control query result; the check is
automated for the local profile by `orchestration/run_local.py`
(`reconciliation.all_match: true` in `run_summary.json`). A visual that cannot
be reconciled does not ship.

## AWS setup note

Honest disclosure: the .pbix file itself is authored on Windows (Power BI
Desktop is Windows-only). This repository ships the measure definitions, the
data contract they rely on, and the reconciliation queries, so the BI layer is
reviewable and reproducible without Windows.
