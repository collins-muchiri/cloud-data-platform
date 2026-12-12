-- SQL control queries for Power BI reconciliation (local DuckDB profile).
-- Each query backs one or more DAX measures in MEASURES.md; numbers must match exactly.

-- Events + Beneficiaries Reached + Target + Gap (KPI cards)
SELECT count(*)                                            AS events,
       sum(beneficiaries_reached)                          AS beneficiaries_reached,
       sum(target_beneficiaries)                           AS beneficiaries_target,
       sum(target_beneficiaries - beneficiaries_reached)   AS gap_to_target
FROM fct_service_deliveries;

-- Completion Rate
SELECT round(avg(CASE WHEN is_completed THEN 1.0 ELSE 0.0 END), 6) AS completion_rate
FROM fct_service_deliveries;

-- Avg Days to Complete
SELECT round(avg(days_to_complete_clean), 6) AS avg_days_to_complete
FROM fct_service_deliveries
WHERE is_completed;

-- Region breakdown (map/bar)
SELECT region,
       count(*)                  AS events,
       sum(beneficiaries_reached) AS beneficiaries_reached,
       round(avg(CASE WHEN is_completed THEN 1.0 ELSE 0.0 END), 6) AS completion_rate
FROM fct_service_deliveries
GROUP BY region
ORDER BY region;

-- Monthly trend
SELECT source_date,
       service_type,
       sum(beneficiaries_reached) AS beneficiaries_reached,
       count(*)                    AS events
FROM fct_service_deliveries
GROUP BY source_date, service_type
ORDER BY source_date;
