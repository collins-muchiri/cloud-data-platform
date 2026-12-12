-- Gold aggregate: headline totals per region (Power BI landing page).
-- Grain: one row per region.
select
    region,
    count(*) as events,
    sum(beneficiaries_reached) as beneficiaries_reached,
    round(avg(case when is_completed then 1.0 else 0.0 end), 6) as completion_rate,
    round(avg(days_to_complete_clean), 2) as avg_days_to_complete
from {{ ref('fct_service_deliveries') }}
group by region
