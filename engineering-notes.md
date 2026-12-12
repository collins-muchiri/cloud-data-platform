# Engineering notes

Running build log for this repository. Newest entries last.

## 2026-12-10 - M2: ingestion pipeline (feature/ingestion-pipeline)

**Built**
- `cdp.config`: profile switch (`CDP_PROFILE=local|aws`); aws requires `CDP_S3_BUCKET`; MinIO endpoint via `CDP_S3_ENDPOINT`.
- `cdp.contracts`: Pydantic contract `ServiceEvent` + `validate_row` as single source of validation truth. Reason codes: `missing_identifier`, `unknown_region`, `unknown_service_type`, `bad_int`, `bad_range`, `bad_bool`, `bad_date`, `missing_completion_days`.
- `cdp.generator`: seeded (42) synthetic programme-performance data; fixed anomaly plan (28 malformed rows) + 6 duplicate re-postings; ground truth computed by replaying the exact contract, so tests can never drift from pipeline behaviour.
- `cdp.stores`: `LocalStorage` / `S3Storage` with identical key layout; atomic writes locally; paginated listing on S3.
- `cdp.ingest`: validate -> dedupe within batch -> bronze Parquet (hive-partitioned by `source_date`) -> quarantine JSONL -> manifest with SHA-256 checksums. Manifests exclude wall-clock time by design, so a rerun is byte-identical, not just survivable.
- `cdp.query`: DuckDB engine over bronze; Athena engine implemented behind the aws profile.
- Tests: 26 passing.

**Decisions**
- `source_date` is a hive partition key only, never a column inside the Parquet payload - matches the Glue/Athena partitioning model.
- Bronze is source-faithful: duplicates stay in bronze only via the *first* occurrence; the re-posted copy is quarantined with `duplicate_event_id`. De-duplication semantics are therefore visible and testable at the boundary, not hidden downstream.
- Quarantine preserves the raw row verbatim plus a reason code - the failure demo is reproducible from any run's JSONL.

**Measured (local run, 2 monthly batches, 234 raw rows)**
- 200 valid rows ingested; 34 quarantined (28 contract failures + 6 duplicates); 0 failures slipped through.
- Rerun of the same batch: byte-identical bronze Parquet and manifest (same SHA-256).
- Local vs S3 (moto) with identical inputs: identical manifests, same manifest SHA-256.
- Ingestion latency: ~1.0s first batch (cold import), ~2ms steady state per batch (134 rows).

**Next**
- dbt silver/gold models (dbt-duckdb local target, dbt-athena aws target).
- Orchestration: Step Functions ASL + local runner; Terraform for S3/Glue/Athena/IAM.
- Power BI measure definitions + SQL reconciliation.
## 2026-12-12 - fix(run_local): purge lake before each run

During the first remote push, a re-run of `run_local.py` with different
`--months`/`--per-month` parameters mixed stale bronze partitions from an
earlier run into the DuckDB staging view (old `source_date` partitions are
never overwritten, only added), so reconciliation correctly failed — the
control totals caught real drift, which is exactly their job. Fix: the runner
now purges `data/lake/` at startup, making every run reproducible from zero.
Re-verified after the fix: 26/26 pytest, and two consecutive e2e runs
(2 months x 50) reconcile exactly (100 valid / 34 quarantined, total
beneficiaries 16,729 == 16,729). CI also pins the tested dbt stack
(`dbt-core==1.12.8`, `dbt-duckdb==1.10.0`) instead of unpinned installs.
