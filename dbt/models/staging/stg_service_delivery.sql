select
    cast(delivery_id as varchar) as delivery_id,
    cast(programme_code as varchar) as programme_code,
    cast(geography_code as varchar) as geography_code,
    cast(partner_code as varchar) as partner_code,
    cast(delivered_date as date) as delivered_date,
    cast(service_type as varchar) as service_type,
    cast(quantity as integer) as quantity,
    cast(unit_cost as decimal(12, 2)) as unit_cost,
    cast(status as varchar) as status,
    cast(quantity as integer) * cast(unit_cost as decimal(12, 2)) as delivery_value
from {{ source('bronze', 'service_delivery') }}
