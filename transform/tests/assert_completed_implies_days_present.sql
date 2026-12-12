-- Business rule: a completed event must record its completion duration.
-- Catches the contract violation that slipped through if bronze integrity broke.
select event_id
from {{ ref('fct_service_deliveries') }}
where is_completed and days_to_complete_clean is null
