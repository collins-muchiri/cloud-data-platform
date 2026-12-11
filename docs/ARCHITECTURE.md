# Cloud platform architecture

## Implemented local vertical slice
CSV source -> schema validation -> accepted records grouped by delivery month -> bronze CSV partitions; invalid rows -> quarantine CSV; source SHA-256 -> immutable run manifest. Reprocessing an identical source is skipped.

## AWS target
Private S3 bucket with public-access blocks, versioning and SSE-S3 -> Glue Data Catalog -> Athena workgroup -> dbt-athena staging and gold models -> Power BI. Terraform provisions the bucket, Glue database/crawler, Athena workgroup and crawler IAM role.

## Data contract
One row represents a service-delivery event. Required fields: delivery_id, programme_code, geography_code, partner_code, delivered_date, service_type, quantity, unit_cost and status. Status must be completed, delayed or planned. Quantity and unit_cost must be non-negative.

## Security boundaries
The bucket is private, encryption is enabled, public access is blocked and the uploader uses the caller's AWS credential chain. No access keys are stored in the repository. Review IAM permissions before production use.
