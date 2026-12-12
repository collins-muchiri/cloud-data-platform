"""Ingestion tests: counts, quarantine content, manifest checksums, idempotency."""
from __future__ import annotations

import json

from cdp.contracts import QuarantinedRecord
from cdp.generator import ANOMALY_PLAN, DUPLICATE_COUNT
from cdp.ingest import run_ingest
from cdp.stores import sha256_hex


def _source_dates(dataset):
    return [k.split("source_date=")[1].split("/")[0] for k in dataset.raw_keys]


def test_ingest_counts_match_generator_ground_truth(settings, storage, dataset):
    expected_quarantine = sum(c for _k, c in ANOMALY_PLAN) + DUPLICATE_COUNT
    for source_date in _source_dates(dataset):
        result = run_ingest(source_date, settings, storage)
        assert result.rows_valid + result.rows_quarantined == result.rows_total

    total_valid = 0
    total_quarantined = 0
    duplicate_total = 0
    for source_date in _source_dates(dataset):
        manifest = json.loads(storage.read_bytes(
            f"manifests/service_events/source_date={source_date}/manifest.json"
        ))
        total_valid += manifest["rows_valid"]
        total_quarantined += manifest["rows_quarantined"]
        duplicate_total += manifest["quarantine_counts"].get("duplicate_event_id", 0)
    assert total_valid == dataset.expected["rows_valid"]
    assert total_quarantined == expected_quarantine
    assert duplicate_total == DUPLICATE_COUNT


def test_invalid_records_reach_quarantine_with_reasons(settings, storage, dataset):
    source_date = _source_dates(dataset)[0]
    result = run_ingest(source_date, settings, storage)
    assert result.rows_quarantined > 0
    lines = storage.read_bytes(result.quarantine_key).decode("utf-8").splitlines()
    records = [QuarantinedRecord.model_validate_json(line) for line in lines]
    reasons = {r.reason_code for r in records}
    assert "unknown_region" in reasons
    assert "bad_int" in reasons
    assert all(r.raw["event_id"] is not None or r.raw.get("event_id") == "" for r in records)


def test_bronze_partition_written(settings, storage, dataset):
    source_date = _source_dates(dataset)[0]
    result = run_ingest(source_date, settings, storage)
    assert storage.exists(result.bronze_key)
    assert result.bronze_key == f"bronze/service_events/source_date={source_date}/part-0000.parquet"


def test_rerun_is_idempotent(settings, storage, dataset):
    """Same batch ingested twice -> byte-identical bronze + manifest."""
    source_date = _source_dates(dataset)[0]
    first = run_ingest(source_date, settings, storage)
    second = run_ingest(source_date, settings, storage)
    first_bronze = storage.read_bytes(first.bronze_key)
    assert first_bronze == storage.read_bytes(second.bronze_key)
    assert first.manifest_sha256 == second.manifest_sha256
    manifest = json.loads(storage.read_bytes(first.manifest_key))
    assert "generated_at" not in manifest  # wall-clock time stays out of manifests
    assert manifest["bronze_sha256"] == sha256_hex(first_bronze)


def test_quarantine_counts_sum_to_quarantined(settings, storage, dataset):
    source_date = _source_dates(dataset)[0]
    result = run_ingest(source_date, settings, storage)
    assert sum(result.quarantine_counts.values()) == result.rows_quarantined
