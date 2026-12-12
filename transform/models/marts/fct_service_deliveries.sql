-- Fact table: one row per service-delivery event, with derived quality fields.
-- Gold layer: consumed by Power BI and by the reconciliation runner.
select
    event_id,
    programme_id,
    region,
    district,
    service_type,
    event_date,
    source_date,
    beneficiaries_reached,
    target_beneficiaries,
    is_completed,
    case when is_completed then days_to_complete end as days_to_complete_clean,
    target_beneficiaries - beneficiaries_reached as gap_to_target
from {{ ref('stg_service_events') }}
