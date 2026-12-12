# cloud-data-platform

**Project 1 (flagship) of the [Data Engineering Portfolio Course](https://github.com/collins-muchiri/data-engineering-portfolio-course)**

Production Cloud Platforms · Analytics Engineering · AI-Powered Evidence Systems

---

## Status

**Build log**

| Milestone | State | Evidence |
|---|---|---|
| M2 — Ingestion | **merged** | 26 passing tests: contracts, generator determinism, idempotent bronze ingest, quarantine, moto S3 parity, DuckDB ground truth. See `engineering-notes.md`. |
| M1 — Design | merged (README + docs) | KPIs, grain and mappings in `docs/ARCHITECTURE.md` |
| M3 — Catalog and transform | in progress | dbt silver/gold on the transform branch |
| M4 — Orchestrate and operate | in progress | Step Functions ASL + Terraform on the orchestration branch |
| M5 — Report and release | pending | Power BI measures + reconciliation |

## Overview

An automated cloud data platform that ingests programme-performance data with Python, lands immutable source data in an S3-shaped bronze zone, catalogs and queries it with Glue/Athena (AWS) or DuckDB (local), transforms it with dbt, orchestrates scheduled runs, and serves trusted reporting through Power BI.

**Business problem.** Programme performance and service-delivery questions — service volumes, timeliness, completion rates and spend across regions and periods — must be answered from trusted, tested data instead of ad-hoc spreadsheets.

**Shared domain.** This project, the analytics-engineering warehouse and the AI evidence platform all serve the same programme-performance domain, so one technical story carries across the whole portfolio.

## One codebase, two execution profiles

| Profile | Storage | Catalog / query | Compute | Cost |
|---|---|---|---|---|
| `CDP_PROFILE=local` (default) | Filesystem or MinIO (same key layout as S3) | DuckDB over hive-partitioned Parquet | This machine | Zero |
| `CDP_PROFILE=aws` | S3 (Terraform-managed) | Glue Data Catalog + Athena | Athena / ECS Fargate | Metered, budgeted |

Every pipeline module is profile-agnostic: the same `run_ingest()` call writes a MinIO-compatible lake locally and real S3 in AWS. Switching is one environment variable, not a fork of the code. This keeps the whole platform runnable and testable before any cloud spend — and makes the AWS path a deployment decision, not a rewrite.

## Architecture

```
Sources (deterministic synthetic generator; public APIs pluggable)
   |  Python ingestion (requests, boto3, Pydantic) — contracts, retries,
   |  timeouts, checksums, manifests, idempotency
   v
Bronze zone (immutable raw, hive-partitioned Parquet; checksums + manifests;
   |         quarantine zone for invalid records with reason codes)
   v
Local: DuckDB over Parquet          AWS: Glue Data Catalog -> Athena
   |                                        (partition-aware SQL)
   v
dbt Core (dbt-duckdb local / dbt-athena aws)
   |  silver = cleaned/conformed, gold = analytics marts + data tests
   v
Power BI (Athena connector + ODBC on AWS; SQL-connected measures reconciled
          to gold queries)

Orchestration: EventBridge Scheduler -> Step Functions (AWS profile)
               run_local.py runner (local profile)
Observability: structured JSON logs everywhere; CloudWatch metrics/alarms on AWS
Delivery: GitHub Actions CI/CD
Security: IAM least privilege, encryption at rest and in transit, managed secrets
```

## Technology stack

| Layer | Choice |
|---|---|
| Language / ingestion | Python (requests, boto3, Pydantic), Docker |
| Storage | Bronze/silver/gold zones + quarantine — S3 (AWS) or MinIO/filesystem (local), identical keys |
| Catalog / query | Glue Data Catalog + Athena (AWS); DuckDB (local) |
| Transformation | dbt Core — dbt-athena (AWS) / dbt-duckdb (local) |
| Orchestration | EventBridge Scheduler + Step Functions (AWS); `run_local.py` (local) |
| Observability | Structured JSON logs; CloudWatch on AWS |
| CI/CD | GitHub Actions |
| IaC | Terraform (`infra/terraform/`) |
| BI | Power BI via Athena connector + ODBC |

**Design rules:** start with Athena; introduce Redshift only when a documented performance or workload requirement justifies it. Batch-first — no streaming or Spark unless a documented workload requires it.

## Quickstart (local, zero cloud spend)

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest                                    # 26 tests
python - <<'PY'
from cdp.config import get_settings
from cdp.stores import LocalStorage
from cdp.generator import build_dataset
from cdp.ingest import run_ingest

s = get_settings({"CDP_LAKE_ROOT": "data/lake"})
st = LocalStorage(s.lake_root)
bundle = build_dataset(st, s, months=1, per_month=50)
sd = bundle.raw_keys[0].split("source_date=")[1].split("/")[0]
print(run_ingest(sd, s, st))
PY
```

Inspect the lake: `data/lake/bronze/service_events/source_date=2025-01-01/part-0000.parquet`, `data/lake/quarantine/...`, `data/lake/manifests/...`.

**AWS deployment** (when ready): `cd infra/terraform && terraform init && terraform apply`, then `CDP_PROFILE=aws CDP_S3_BUCKET=<bucket> ...` — full steps in `docs/REPRODUCE.md`.

## Data contracts

Every raw record is validated before bronze. Invalid records are quarantined verbatim with a machine-readable reason code:

| Reason code | Meaning |
|---|---|
| `missing_identifier` | empty `event_id`, `programme_id` or `district` |
| `unknown_region` | region not in the registry (7 Kenyan regions) |
| `unknown_service_type` | service type not in the registry (3 types) |
| `bad_int` / `bad_range` | non-integer or negative counts |
| `bad_bool` | `completed` not true/false |
| `bad_date` | non-ISO date |
| `missing_completion_days` | `completed=true` without `days_to_complete` |
| `duplicate_event_id` | re-posted event within a batch |

## Data policy

Fully synthetic, seeded (42) programme-performance records — no personal data, no scraped content. The generator's ground-truth aggregates are asserted against by the tests, so the pipeline is verified against known truth.

## Related

- Course hub: [data-engineering-portfolio-course](https://github.com/collins-muchiri/data-engineering-portfolio-course)
- Sister projects: [analytics-engineering-warehouse](https://github.com/collins-muchiri/analytics-engineering-warehouse), [ai-evidence-platform](https://github.com/collins-muchiri/ai-evidence-platform)
