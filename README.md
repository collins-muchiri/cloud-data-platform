# cloud-data-platform

**Project 1 (flagship) of the [Data Engineering Portfolio Course](https://github.com/collins-muchiri/data-engineering-portfolio-course)**

Production Cloud Platforms · Analytics Engineering · AI-Powered Evidence Systems

---

## Status

**Week 1 — scaffolding.** This repository is the build home for the flagship project. Architecture, source code, tests, demo and measured results land here as the course progresses. See the [course plan](https://github.com/collins-muchiri/data-engineering-portfolio-course/blob/main/COURSE_PLAN.md) for the full specification and [SYLLABUS.md](https://github.com/collins-muchiri/data-engineering-portfolio-course/blob/main/SYLLABUS.md) for the week-by-week schedule (build weeks 11–16, release at Week 16).

## Overview

Build an automated cloud data platform that ingests public and synthetic programme-performance data with Python, lands immutable source data in Amazon S3, catalogs and queries it with the AWS Glue Data Catalog and Athena, transforms it with dbt, orchestrates scheduled runs, and serves trusted reporting through Power BI.

**Business problem.** Programme performance and service-delivery questions — service volumes, timeliness, completion rates and spend across regions and periods — must be answered from trusted, tested data instead of ad-hoc spreadsheets.

**Shared domain.** This project, the analytics-engineering warehouse and the AI evidence platform all serve the same programme-performance domain, so one technical story carries across the whole portfolio.

## Architecture

```
Sources (public APIs + synthetic CSV)
   |  Python ingestion (requests, boto3, Pydantic) — contracts, pagination,
   |  retries, timeouts, checksums, manifests, idempotency
   v
S3 bronze zone (immutable raw, partitioned Parquet; checksums + manifests;
   |            quarantine zone for invalid records)
   v
AWS Glue Data Catalog -> Amazon Athena (partition-aware SQL)
   v
dbt Core (dbt-athena): silver = cleaned/conformed, gold = analytics marts
   |  data tests, structured logs, documentation
   v
Power BI (Amazon Athena connector + ODBC) — measures reconciled to SQL

Orchestration: EventBridge Scheduler -> Step Functions
   (ingest -> validate -> transform -> test -> notify)
Observability: CloudWatch structured logs, metrics, alarms; runbook
Delivery: GitHub Actions CI/CD; ECS Fargate and/or Glue ETL compute
Security: IAM least privilege, encryption at rest and in transit, managed secrets
```

## Technology stack

| Layer | Choice |
|---|---|
| Language / ingestion | Python (requests, boto3, Pydantic), Docker |
| Storage | Amazon S3 — bronze (raw), silver (curated), gold (analytics) zones + quarantine |
| Catalog / query | AWS Glue Data Catalog, Amazon Athena |
| Transformation | dbt Core with dbt-athena |
| Orchestration | EventBridge Scheduler + Step Functions |
| Compute | ECS Fargate and/or AWS Glue ETL |
| Observability | CloudWatch structured logs, metrics, alarms |
| CI/CD | GitHub Actions |
| BI | Power BI via Amazon Athena connector + ODBC |

**Design rules:** start with Athena; introduce Redshift only when a documented performance or workload requirement justifies it. Batch-first — no streaming or Spark unless a documented workload requires it.

## Build milestones

- **M1 — Design:** business questions and report wireframes; KPI formulas, grain, units, exclusions, freshness; fact/dimension design and source-to-target mappings.
- **M2 — Ingestion:** tested Python loader locally; private S3 raw zone; data contracts and manifests in place.
- **M3 — Catalog and transform:** Glue metadata registration; Athena validation queries; dbt staging, intermediate and gold models with tests.
- **M4 — Orchestrate and operate:** scheduler and state-machine workflow; structured logging, metrics, alarms; IAM least privilege, encryption, secret management; cost budgets and safeguards.
- **M5 — Report and release:** Power BI via Athena ODBC; measure reconciliation; CI/CD; runbooks, architecture docs, release instructions, teardown tests.

## Acceptance criteria

- [ ] Reproducible scheduled runs; idempotent reruns.
- [ ] Invalid records quarantined with visible failure reporting.
- [ ] dbt tests pass in CI; transformations are tested.
- [ ] Power BI measures reconcile to SQL.
- [ ] Documented costs within budget; teardown documented and tested.
- [ ] Least-privilege IAM, encryption and secret management verified.
- [ ] Public/synthetic source data and licence notes documented.

## Deliverables for publication

- [ ] **Architecture** — `docs/ARCHITECTURE.md` with diagrams and rationale.
- [ ] **Source code** — clean, commented, versioned; tagged releases from v0.1.0.
- [ ] **Reproduction instructions** — end-to-end from a clean machine (README quickstart + setup guide).
- [ ] **Automated tests** — pytest suites and dbt tests in GitHub Actions CI.
- [ ] **Short demonstration** — screenshots or recording of a scheduled run feeding a live dashboard.
- [ ] **Honest performance results** — `docs/RESULTS.md`: measured pipeline behaviour, cost report, failure demos, disclosed methods.

## Engineering notes

- Key features built into the ingestion layer: data contracts, pagination, retries, timeouts, idempotency, manifests, checksums, quarantine of invalid records, Parquet output, partition-aware queries.
- Security: IAM least privilege, encryption at rest and in transit, managed secrets, no credentials in code.
- Cost: AWS budgets and alarms; scan-cost comparisons documented; tested teardown procedure.

## Related

- Course hub: [data-engineering-portfolio-course](https://github.com/collins-muchiri/data-engineering-portfolio-course)
- Sister projects: [analytics-engineering-warehouse](https://github.com/collins-muchiri/analytics-engineering-warehouse), [ai-evidence-platform](https://github.com/collins-muchiri/ai-evidence-platform)

## Research and validation evidence

- [Evidence-led case study](docs/EVIDENCE_CASE_STUDY.md): Architecture scaffold with executed local ingestion reference; AWS resources not deployed.
- [Reproducible experiment](docs/evidence_experiment.py) and [improvement register](docs/improvement_register.csv).
- Results are bounded to the documented experiment; production impact is not claimed.
