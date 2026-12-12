"""Query-engine tests: DuckDB over bronze must reproduce generator ground truth."""
from __future__ import annotations

from cdp.query import DuckDBEngine


def test_bronze_view_matches_ground_truth(settings, storage, dataset, ingested):
    engine = DuckDBEngine(settings)
    (count, total) = engine.sql(
        "SELECT count(*), sum(beneficiaries_reached) FROM bronze_service_events"
    )[0]
    assert count == dataset.expected["rows_valid"]
    assert total == dataset.expected["total_beneficiaries"]


def test_partition_pruning(settings, dataset, ingested):
    engine = DuckDBEngine(settings)
    source_dates = [k.split("source_date=")[1].split("/")[0] for k in dataset.raw_keys]
    first = source_dates[0]
    (count,) = engine.sql(
        f"SELECT count(*) FROM bronze_service_events WHERE source_date = '{first}'"
    )[0]
    per_month_valid = dataset.expected["rows_valid"] // len(source_dates)
    assert count < dataset.expected["rows_valid"]  # partition filter reduced rows
    assert count == per_month_valid


def test_region_aggregate_matches_ground_truth(settings, dataset, ingested):
    engine = DuckDBEngine(settings)
    rows = engine.sql(
        """
        SELECT region, sum(beneficiaries_reached) AS reached
        FROM bronze_service_events
        GROUP BY region
        ORDER BY region
        """
    )
    duckdb_by_region = {region: reached for region, reached in rows}
    assert duckdb_by_region == dataset.expected["beneficiaries_by_region"]


def test_service_type_aggregate_matches_ground_truth(settings, dataset, ingested):
    engine = DuckDBEngine(settings)
    rows = engine.sql(
        """
        SELECT service_type, sum(beneficiaries_reached) AS reached
        FROM bronze_service_events
        GROUP BY service_type
        """
    )
    duckdb_by_service = {service: reached for service, reached in rows}
    assert duckdb_by_service == dataset.expected["beneficiaries_by_service_type"]
