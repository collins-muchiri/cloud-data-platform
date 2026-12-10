import csv
from pathlib import Path
from cloud_platform.ingest import ingest_csv

FIELDS = ["delivery_id", "programme_code", "geography_code", "partner_code",
          "delivered_date", "service_type", "quantity", "unit_cost", "status"]

def write_source(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

def row(**changes):
    item = dict(delivery_id="D-1", programme_code="EDU-01", geography_code="KE-NAI",
        partner_code="ORG-01", delivered_date="2026-01-03", service_type="training",
        quantity="2", unit_cost="12.5", status="completed")
    item.update(changes)
    return item

def test_accepts_valid_and_quarantines_bad_record(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [row(), row(delivery_id="D-2", delivered_date="bad")])
    result = ingest_csv(source, tmp_path / "out")
    assert result.accepted_rows == 1 and result.quarantined_rows == 1
    assert Path(result.data_paths[0]).is_file() and Path(result.quarantine_path).is_file()

def test_same_file_is_idempotent(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [row()])
    output = tmp_path / "out"
    first = ingest_csv(source, output)
    second = ingest_csv(source, output)
    assert not first.already_processed and second.already_processed
    assert first.checksum_sha256 == second.checksum_sha256

def test_mixed_month_file_is_partitioned_by_month(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [row(), row(delivery_id="D-2", delivered_date="2026-02-01")])
    result = ingest_csv(source, tmp_path / "out")
    assert len(result.data_paths) == 2
    assert any("delivered_month=01" in path for path in result.data_paths)
    assert any("delivered_month=02" in path for path in result.data_paths)

def test_missing_header_fails_fast(tmp_path):
    source = tmp_path / "bad.csv"
    source.write_text("delivery_id,programme_code\nD-1,EDU-01\n", encoding="utf-8")
    try:
        ingest_csv(source, tmp_path / "out")
    except ValueError as exc:
        assert "missing required columns" in str(exc)
    else:
        raise AssertionError("Expected source contract validation to fail")
