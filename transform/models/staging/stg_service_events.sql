-- Typed staging view over the immutable bronze zone.
-- source_date arrives as a hive partition key, not a payload column.
with bronze as (
    select *
    from read_parquet(
        '{{ env_var("CDP_BRONZE_GLOB", "data/lake/bronze/service_events/source_date=*/*.parquet") }}',
        hive_partitioning = true
    )
)

select
    event_id,
    programme_id,
    region,
    district,
    service_type,
    cast(event_date as date) as event_date,
    beneficiaries_reached,
    target_beneficiaries,
    completed as is_completed,
    days_to_complete,
    source_date
from bronze
