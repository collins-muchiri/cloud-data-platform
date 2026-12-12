-- Business rule: beneficiaries reached must not exceed the stated target,
-- and counts must be non-negative.
select event_id
from {{ ref('fct_service_deliveries') }}
where beneficiaries_reached < 0
   or target_beneficiaries < 0
   or beneficiaries_reached > target_beneficiaries
