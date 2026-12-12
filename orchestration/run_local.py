#!/usr/bin/env python
"""Local end-to-end pipeline runner (local profile, zero cloud spend).

Steps: generate deterministic raw data -> ingest every monthly batch into
bronze (contract validation, quarantine, manifests) -> dbt build (staging ->
marts + data tests) -> reconcile dbt mart outputs against the generator's
ground-truth aggregates. Exits non-zero on any mismatch, and writes
orchestration/run_summary.json with measured counts and timings.

The AWS profile runs the same logical steps via Step Functions (see
orchestration/statemachine.asl.json); this script is its local twin.

Each invocation purges data/lake/ first, so a run is reproducible from zero
and never mixes partitions from previous runs with different parameters.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

from cdp.config import get_settings  # noqa: E402
from cdp.generator import build_dataset  # noqa: E402
from cdp.ingest import run_ingest  # noqa: E402
from cdp.logging_utils import get_logger  # noqa: E402
from cdp.stores import LocalStorage  # noqa: E402


def reconcile_marts(warehouse_path: Path, expected: dict) -> dict:
    """Compare dbt mart outputs to the generator's ground-truth aggregates."""
    import duckdb

    con = duckdb.connect(str(warehouse_path), read_only=True)
    try:
        (fact_rows, fact_reached, fact_completed) = con.execute(
            """
            SELECT count(*), sum(beneficiaries_reached),
                   sum(CASE WHEN is_completed THEN 1 ELSE 0 END)
            FROM fct_service_deliveries
            """
        ).fetchone()

        region_rows = con.execute(
            "SELECT region, beneficiaries_reached FROM agg_region_summary"
        ).fetchall()
        fact_by_region = {region: reached for region, reached in region_rows}

        service_rows = con.execute(
            """
            SELECT service_type, sum(beneficiaries_reached)
            FROM fct_service_deliveries
            GROUP BY service_type
            """
        ).fetchall()
        fact_by_service = {service: reached for service, reached in service_rows}

        fact_rate = round(fact_completed / fact_rows, 6) if fact_rows else 0.0
        checks = {
            "fact_rows": (fact_rows, expected["rows_valid"]),
            "total_beneficiaries": (fact_reached, expected["total_beneficiaries"]),
            "completed_events": (fact_completed, expected["completed_events"]),
            "completion_rate": (fact_rate, expected["completion_rate"]),
            "beneficiaries_by_region": (fact_by_region, expected["beneficiaries_by_region"]),
            "beneficiaries_by_service_type": (fact_by_service, expected["beneficiaries_by_service_type"]),
        }
        return {
            "all_match": all(a == b for a, b in checks.values()),
            "checks": {name: {"dbt": a, "expected": b} for name, (a, b) in checks.items()},
        }
    finally:
        con.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--months", type=int, default=6, help="monthly batches to generate")
    parser.add_argument("--per-month", type=int, default=250, help="valid rows per month")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--skip-dbt", action="store_true", help="ingest only; skip transform")
    args = parser.parse_args()

    log = get_logger("cdp.run_local")
    started = time.monotonic()
    settings = get_settings({"CDP_LAKE_ROOT": str(REPO_ROOT / "data" / "lake")})
    storage = LocalStorage(settings.lake_root)

    # Reproducible from zero: purge any leftover lake/warehouse state so this
    # run's outputs reflect exactly this run's parameters - no cross-run
    # partition accumulation can leak into bronze (and therefore into dbt).
    if settings.lake_root.is_dir():
        shutil.rmtree(settings.lake_root)

    log.info("run_local.started", extra={"event": "run_local.started", "profile": settings.profile})
    bundle = build_dataset(storage, settings, seed=args.seed, months=args.months, per_month=args.per_month)
    log.info(
        "generator.completed",
        extra={
            "event": "generator.completed",
            "rows_total": bundle.expected["rows_total"],
            "rows_quarantined": bundle.expected["rows_quarantined"],
        },
    )

    ingest_results = []
    for key in bundle.raw_keys:
        source_date = key.split("source_date=")[1].split("/")[0]
        result = run_ingest(source_date, settings, storage)
        ingest_results.append(
            {
                "source_date": result.source_date,
                "rows_valid": result.rows_valid,
                "rows_quarantined": result.rows_quarantined,
                "manifest_sha256": result.manifest_sha256,
            }
        )

    dbt_exit = 0
    reconciliation: dict = {"skipped": True}
    if not args.skip_dbt:
        dbt_exit = subprocess.call(
            [
                "dbt", "build",
                "--project-dir", str(REPO_ROOT / "transform"),
                "--profiles-dir", str(REPO_ROOT / "transform" / "profiles"),
                "--target", "local",
            ],
            cwd=str(REPO_ROOT),
        )
        if dbt_exit == 0:
            reconciliation = reconcile_marts(settings.lake_root / "warehouse.duckdb", bundle.expected)
            log.info(
                "reconciliation.completed",
                extra={"event": "reconciliation.completed", "error": None if reconciliation["all_match"] else "mismatch"},
            )

    duration_ms = int((time.monotonic() - started) * 1000)
    summary = {
        "seed": args.seed,
        "months": args.months,
        "per_month": args.per_month,
        "profile": settings.profile,
        "ingest": ingest_results,
        "expected": bundle.expected,
        "dbt_exit_code": dbt_exit,
        "reconciliation": reconciliation,
        "duration_ms": duration_ms,
    }
    (REPO_ROOT / "orchestration" / "run_summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    log.info(
        "run_local.completed",
        extra={
            "event": "run_local.completed",
            "duration_ms": duration_ms,
            "rows_valid": bundle.expected["rows_valid"],
            "rows_quarantined": bundle.expected["rows_quarantined"],
        },
    )

    ok = dbt_exit == 0 and reconciliation.get("all_match", True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
