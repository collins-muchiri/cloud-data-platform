"""Generator tests: determinism, expected counts, ground-truth consistency."""
from __future__ import annotations

from cdp.config import get_settings
from cdp.generator import ANOMALY_PLAN, DUPLICATE_COUNT, build_dataset
from cdp.stores import LocalStorage


def _build(tmp_path, months=2, per_month=100):
    settings = get_settings({"CDP_LAKE_ROOT": str(tmp_path / "lake")})
    storage = LocalStorage(settings.lake_root)
    return build_dataset(storage, settings, months=months, per_month=per_month)


def test_dataset_is_deterministic(tmp_path):
    first = _build(tmp_path)
    second = _build(tmp_path)
    assert first.rows == second.rows
    assert first.expected == second.expected


def test_raw_files_written_per_month(tmp_path):
    bundle = _build(tmp_path)
    assert len(bundle.raw_keys) == 2
    for key in bundle.raw_keys:
        assert key.startswith("raw/service_events/source_date=")
        assert key.endswith("part-0000.csv")


def test_expected_counts_match_injection_plan(tmp_path):
    bundle = _build(tmp_path)
    anomaly_total = sum(count for _kind, count in ANOMALY_PLAN)
    assert bundle.expected["rows_total"] == 2 * 100 + anomaly_total + DUPLICATE_COUNT
    assert bundle.expected["rows_valid"] == 2 * 100  # all injected rows fail
    assert bundle.expected["rows_quarantined"] == anomaly_total + DUPLICATE_COUNT
    counts = bundle.expected["quarantine_counts"]
    assert counts["duplicate_event_id"] == DUPLICATE_COUNT
    for kind, count in ANOMALY_PLAN:
        assert counts[kind] == count, f"{kind}: expected {count}, got {counts.get(kind)}"


def test_ground_truth_aggregates_consistent(tmp_path):
    bundle = _build(tmp_path)
    gt = bundle.expected
    assert gt["total_beneficiaries"] == sum(gt["beneficiaries_by_region"].values())
    assert gt["total_beneficiaries"] == sum(gt["beneficiaries_by_service_type"].values())
    assert gt["rows_valid"] > 0
    assert 0.0 < gt["completion_rate"] < 1.0
