select
    programme_code,
    geography_code,
    date_trunc('month', delivered_date) as reporting_month,
    count(*) as delivery_events,
    sum(case when status = 'completed' then 1 else 0 end) as completed_events,
    sum(quantity) as delivered_quantity,
    sum(delivery_value) as total_delivery_value,
    cast(sum(case when status = 'completed' then 1.0 else 0.0 end) / nullif(count(*), 0) as decimal(10, 4)) as completion_rate
from {{ ref('stg_service_delivery') }}
group by 1, 2, 3
