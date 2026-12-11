# Project 1 — cloud-data-platform: Completion Plan

**Build window:** Weeks 11–16 · **Release:** Week 16 (Gate C) · **Start:** immediately after P2-1 (design tasks M1 can start in Week 6 spare time).

Companion file: `CODE_IMPLEMENTATION_GUIDE.md` on this branch contains the full file-by-file code for every task below.

The repository's own `docs/RELEASE_AND_DEPLOYMENT_PLAN.md` defines gates M0–M7; this plan maps those gates to weeks and tasks. The local ingestion slice is done; everything below is the AWS build-out plus release discipline.

## Task list

| # | Task | Week | Effort | Ends with |
|---|---|---|---|---|
| P1-1 | M1 design: business questions, KPI sheet, fact/dimension map | 6 (spare) – 11 | 5 h | `docs/DESIGN.md` with KPI formulas, grain, source-to-target mapping |
| P1-2 | Terraform infra: private S3 bucket, Glue database, Athena workgroup, IAM role, budgets | 11–12 | 8 h | `infra/` with `terraform plan` reviewed; no apply without review |
| P1-3 | AWS landing: apply infra, run ingestion against real S3 | 12 | 5 h | Bronze partitions + manifests in S3; encryption verified |
| P1-4 | Glue Catalog + Athena validation queries | 12–13 | 5 h | External table DDL applied; Athena row-count/duplicate/null queries retained |
| P1-5 | dbt-athena: profile, partition-aware models, full test suite | 13 | 7 h | `dbt build` green on Athena; gold mart matches staging totals |
| P1-6 | Structured logging, metrics, alarms | 14 | 4 h | `logging_utils.py` + CloudWatch log group, alarm, dashboard |
| P1-7 | Orchestration: ECS task def, Step Functions state machine, EventBridge schedule | 14 | 7 h | Scheduled end-to-end run (ingest → validate → transform → test → notify) |
| P1-8 | Security hardening + cost controls | 15 | 4 h | Least-privilege IAM verified; AWS Budgets alarm; teardown tested |
| P1-9 | CI/CD: deploy workflow (OIDC), release tagging | 15 | 4 h | Tagged deploy workflow; branch protection on `main` |
| P1-10 | Power BI via Athena ODBC + reconciliation | 16 | 6 h | Dashboard measures reconciled to SQL; screenshots in `docs/demo/` |
| P1-11 | Results, runbook, demo recording, release v0.2.0/v1.0.0, Gate C | 16 | 6 h | All M-gates passed; tagged release; demo published |

## Detailed steps

### P1-1 — Design (M1)

1. Write `docs/DESIGN.md`: the five business questions (service volumes, timeliness, completion, spend, trend), one KPI sheet with exact formulas, units, exclusions and freshness, fact grain (one row per service-delivery event — same as Project 2), and a source-to-target mapping table from `contracts.py` REQUIRED_COLUMNS to bronze → staging → gold columns.
2. Cross-check against Project 2's metric dictionary so the shared domain uses identical definitions. Merge via PR `feature/design`.

### P1-2 — Terraform infrastructure (M1/M2 prep)

1. Create `infra/terraform/` with `main.tf`, `variables.tf`, `outputs.tf`, `iam.tf` (full file contents in `CODE_IMPLEMENTATION_GUIDE.md` on this branch, Part B §B1): private S3 bucket with versioning, SSE-S3, public-access block; Glue database `programme_analytics`; Glue crawler over `s3://.../bronze/`; Athena workgroup with query-result location and scan-limit bytes; CloudWatch log group; IAM role for the pipeline (S3 put/get, glue, athena, logs, ecr, ecs — least privilege).
2. `terraform fmt && terraform init && terraform validate && terraform plan`. Review the plan against the M1 gate checklist (IAM actions, encryption, public-access block, lifecycle, estimated cost). Apply only after your own review — the release plan forbids blind applies.
3. Configure AWS Budgets (a `aws_budgets_budget` resource) with a monthly threshold alarm to SNS. Merge via PR `feature/terraform-baseline`.

### P1-3 — AWS landing (M2)

1. Apply the stack. Create the ECR repository and push the existing Dockerfile image.
2. Run the ingestion against real S3: `cloud-ingest ingest --source data/sample_service_delivery.csv --output-dir output --s3-bucket <bucket> --aws-region <region>` (the code already uploads bronze partitions and quarantine with SSE).
3. Verify in the console: object encryption headers, partition path layout, manifest JSON contents; confirm a second run is skipped as idempotent. Capture evidence into `docs/RESULTS.md`. Merge via PR `feature/aws-landing`.

### P1-4 — Glue Catalog + Athena (M3)

1. Run the external-table DDL from `CODE_IMPLEMENTATION_GUIDE.md` on this branch, Part B §B2 (`infra/athena/ddl_service_delivery.sql`) — a deterministic CREATE EXTERNAL TABLE over `s3://<bucket>/bronze/` with `PARTITIONED BY (delivered_year string, delivered_month string)` and a CSV SerDe. Run `MSCK REPAIR TABLE` (or crawler) to load partitions.
2. Execute and save Athena validation queries (query IDs + scanned bytes into `docs/RESULTS.md`): total row count, null counts per column, duplicate `delivery_id` count, a partition-pruned month query — record scanned-bytes comparison to demonstrate partition pruning. Merge via PR `feature/athena-catalog`.

### P1-5 — dbt-athena (M4 transformation half)

1. Replace `dbt/profiles.yml.example` with an Athena profile (`type: athena`, `s3_staging_dir`, `s3_data_dir`, region, database, workgroup, threads 4) — full contents in Part B §B3.
2. Update `dbt/models/sources.yml` to the Glue-cataloged table and document the partition-aware read pattern; keep the existing `stg_service_delivery` logic and add the conformed `dim_date` gold model plus the full `schema.yml` test set (see code guide Part B, section B3).
3. Extend `dbt/models/schema.yml` with the full test set (unique/not-null delivery_id, accepted status values, non-negative amounts via the custom `test_non_negative` macro — same macro as Project 2).
4. `dbt debug && dbt build` against Athena; reconcile the gold mart totals against a bronze Athena control query (this is C8). Merge via PR `feature/dbt-athena`.

### P1-6 — Observability (M4 operations half)

1. Add `src/cloud_platform/logging_utils.py` (structured JSON logs with run_id, checksum, accepted/quarantined counts, duration — contents in Part B §B4) and wire it into `cli.py`.
2. Terraform: CloudWatch log group with retention, a metric alarm on pipeline failure (EventBridge rule on Step Functions `FAILED` → SNS → email), and a CloudWatch dashboard JSON. Merge via PR `feature/observability`.

### P1-7 — Orchestration (M5)

1. Add `infra/ecs/task-definition.json` (Fargate, the ECR image, the pipeline IAM role, environment: bucket/region/dataset paths) and `infra/stepfunctions/state_machine.asl.json` with states: `RunPipeline` (ECS RunTask + wait for completion) → `CheckQuarantine` (Choice on output) → `NotifySuccess`/`NotifyFailure` (SNS) — full ASL in Part B §B5.
2. Terraform: `aws_scheduler_schedule` (EventBridge Scheduler) triggering the state machine weekly, plus the ECS cluster/service wiring.
3. Trigger one manual execution, verify the state machine path, logs, alarm behaviour (simulate a failure by corrupting a source file once), and record run ARNs in `docs/RESULTS.md`. Merge via PR `feature/orchestration`.

### P1-8 — Security and cost (M5)

1. Verify least privilege: run the pipeline with only the pipeline role; anything failing that should succeed means the policy is too narrow, anything succeeding that should fail means too broad. Record the IAM policy JSON reviewed.
2. Test the documented teardown (`terraform destroy` on a scratch copy) and restore; test bucket lifecycle rules. Record cost observations (S3 storage, Athena scans, ECS run minutes) in `docs/RESULTS.md`. Merge via PR `feature/security-cost`.

### P1-9 — CI/CD (M6 prep)

1. Add `.github/workflows/deploy.yml`: on tag `v*` → configure AWS credentials via GitHub OIDC role → `terraform plan -out` (manual apply gate) → build/push image → no automatic prod apply without approval. Repository secrets: none (OIDC only). Full workflow in Part B §B6.
2. Enable branch protection on `main`. Merge via PR `feature/deploy-workflow`.

### P1-10 — Power BI (M6)

1. Install the Amazon Athena ODBC driver; connect Power BI Desktop to the Athena workgroup; import gold tables.
2. Build dashboard measures as thin DAX over gold columns; reconcile each against the Athena SQL control query (C8) and record evidence. Capture screenshots into `docs/demo/`. Merge via PR `feature/power-bi`.

### P1-11 — Release (M7, Week 16)

1. Fill `docs/RESULTS.md`: every measured number with method (CI results, ingestion throughput at documented row count, Athena scan bytes, ECS run duration, monthly cost from billing, dashboard reconciliation).
2. Record the 5–8 minute demo (clean install → tests → ingestion → manifest → S3 → Athena → dbt test → dashboard) into `docs/demo/`.
3. Complete the self-review checklist; write `docs/RUNBOOK.md` (run, diagnose from run ID, recover, tear down); tag v0.2.0 (hosted pipeline) then v1.0.0 (monitored/scheduled/demonstrated) per the release plan's three-stage target. Pass Gate C. Merge/release PRs: `feature/release-v1`.

## PR discipline

Identical to Project 2: one task = one branch = one PR; CI green before merge; squash-merge with task ID; branch protection on `main`. Infrastructure changes additionally require the reviewed `terraform plan` pasted into the PR description.
