-- Gold aggregate: monthly performance by region and service type.
-- Grain: one row per (source_date month, region, service_type).
select
    source_date,
    region,
    service_type,
    count(*) as events,
    sum(beneficiaries_reached) as beneficiaries_reached,
    sum(target_beneficiaries) as beneficiaries_target,
    round(avg(case when is_completed then 1.0 else 0.0 end), 6) as completion_rate,
    round(avg(days_to_complete_clean), 2) as avg_days_to_complete
from {{ ref('fct_service_deliveries') }}
group by source_date, region, service_type
