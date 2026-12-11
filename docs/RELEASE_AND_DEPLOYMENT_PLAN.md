# Cloud Data Platform: Release and Deployment Plan

**Release target:** v0.1.0 reproducible local vertical slice; v0.2.0 AWS-hosted pipeline; v1.0.0 monitored, scheduled and demonstrated platform.

## Outcome and acceptance criteria
A reviewer can clone the repository, install the package, run the ingestion tests, ingest the sample CSV, inspect the manifest and monthly partitions, and understand exactly which AWS resources are optional. The hosted release is accepted only when S3, Glue Catalog, Athena, dbt, orchestration and BI reconciliation have been exercised in an AWS account.

## Architecture
Source CSV/API -> Python contract validation -> accepted bronze partitions + rejected-row quarantine -> S3 -> Glue Data Catalog -> Athena -> dbt staging/gold models -> Power BI. Scheduling and monitoring are orchestration/operations layers, not implied by a successful local CLI run.

## Milestones and gates
1. **M0, local reproducibility:** clean clone; Python 3.11/3.12; install; pytest; sample ingestion; second run is idempotent. Save terminal output and environment versions.
2. **M1, infrastructure review:** Terraform fmt/validate/plan; inspect IAM actions, bucket policy, encryption, versioning, public access block, lifecycle and estimated costs. No apply until a human reviews the plan.
3. **M2, AWS landing:** create a dedicated least-privilege role and private S3 bucket; upload sample; verify object encryption, partition paths and manifest. Never commit credentials.
4. **M3, catalog and query:** run Glue crawler or explicit table DDL; query row counts, nulls, duplicate IDs and partition pruning in Athena; retain query IDs and scanned bytes.
5. **M4, transformations:** install a compatible dbt-athena adapter; run dbt debug/run/test; reconcile gold totals to bronze control queries.
6. **M5, orchestration and operations:** schedule ingestion only after idempotency and retry tests; configure failure alerts, run history, dead-letter/quarantine handling and documented recovery.
7. **M6, BI and release:** build Power BI model from governed gold tables; validate DAX against SQL; publish only with an approved workspace; record refresh evidence and screenshots.
8. **M7, v1.0 release:** clean-room reproduction by a second operator, tagged release, demo recording and results report.

## Reproduction commands
```bash
python -m venv .venv
# activate .venv for your OS
python -m pip install -e ".[dev]"
pytest -q
cloud-ingest ingest --source data/sample_service_delivery.csv --output-dir output
```
Optional AWS upload uses an IAM role/profile and `.[aws]`; use a dedicated test bucket. Do not use production data in the demo.

## Quality, security and observability
Test schema drift, malformed dates, negative measures, duplicate IDs, mixed-month input, retry after partial upload, checksum changes and repeated runs. Emit structured run ID, source checksum, accepted/rejected counts, duration and S3 object URIs. Alert on failed runs, unusual quarantine rate and stale partitions. Apply least privilege, encryption, private networking where appropriate, lifecycle/retention and secret scanning.

## Demonstration package
Provide a 5-8 minute recording: clean install -> tests -> ingestion -> manifest -> S3 object -> Glue/Athena query -> dbt test -> Power BI KPI reconciliation. Include architecture diagram, sanitized logs, SQL, Terraform plan, test report, actual cost and latency observations. Label any not-yet-deployed stage as a simulation.

## Roles
Solo maintainer acts as engineer/release owner; product owner defines delivery KPIs; QA owns acceptance and regression evidence; security reviewer checks IAM and data protection; technical writer maintains runbook and architecture. A second operator performs the clean-room reproduction.

## Release decision
Do not tag v1.0 until all M0-M7 gates pass. AWS cost, runtime, scan bytes and refresh duration must be measured, never estimated as observed results.
