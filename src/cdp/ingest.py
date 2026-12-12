"""Bronze ingestion: validate -> write immutable partitioned bronze + quarantine + manifest.

Idempotency contract: every output key is derived from (dataset, source_date),
never from wall-clock time. Re-running a batch overwrites the same partition
with byte-identical Parquet and an identical manifest - manifests deliberately
exclude timestamps so a rerun is verifiable, not just survivable.
"""
from __future__ import annotations

import csv
import io
import json
import time
from dataclasses import dataclass

import pyarrow as pa
import pyarrow.parquet as pq

from .config import Settings
from .contracts import CSV_COLUMNS, QuarantinedRecord, ServiceEvent, validate_row
from .logging_utils import get_logger
from .stores import Storage, sha256_hex

log = get_logger("cdp.ingest")

# source_date is intentionally NOT stored inside the Parquet payload: it is
# the hive partition key (source_date=YYYY-MM-01), matching the Athena/Glue
# partitioning model.
EVENT_SCHEMA = pa.schema(
    [
        ("event_id", pa.string()),
        ("programme_id", pa.string()),
        ("region", pa.string()),
        ("district", pa.string()),
        ("service_type", pa.string()),
        ("event_date", pa.date32()),
        ("beneficiaries_reached", pa.int64()),
        ("target_beneficiaries", pa.int64()),
        ("completed", pa.bool_()),
        ("days_to_complete", pa.int64()),
    ]
)


@dataclass(frozen=True)
class IngestResult:
    source_date: str
    input_key: str
    bronze_key: str
    quarantine_key: str
    manifest_key: str
    manifest_sha256: str
    rows_total: int
    rows_valid: int
    rows_quarantined: int
    quarantine_counts: dict


def run_ingest(source_date: str, settings: Settings, storage: Storage, dataset: str = "service_events") -> IngestResult:
    """Ingest one raw batch (one source_date) into bronze.

    Steps: read raw CSV -> validate every row against its contract ->
    de-duplicate within the batch -> write bronze Parquet + quarantine JSONL +
    manifest. Invalid records never reach bronze.
    """
    started = time.monotonic()
    input_key = settings.key(settings.raw_prefix, dataset, f"source_date={source_date}", "part-0000.csv")
    raw_bytes = storage.read_bytes(input_key)

    valid: list[ServiceEvent] = []
    quarantined: list[QuarantinedRecord] = []
    seen: set[str] = set()
    rows = list(csv.DictReader(io.StringIO(raw_bytes.decode("utf-8"))))
    for row in rows:
        try:
            event = validate_row(row)
        except Exception as exc:
            reason = getattr(exc, "reason_code", "unexpected_error")
            quarantined.append(
                QuarantinedRecord(
                    reason_code=reason,
                    detail=str(exc),
                    source_file=input_key,
                    raw={col: row.get(col) for col in CSV_COLUMNS},
                )
            )
            continue
        if event.event_id in seen:
            quarantined.append(
                QuarantinedRecord(
                    reason_code="duplicate_event_id",
                    detail=f"event_id {event.event_id} already ingested in this batch",
                    source_file=input_key,
                    raw={col: row.get(col) for col in CSV_COLUMNS},
                )
            )
            continue
        seen.add(event.event_id)
        valid.append(event)

    bronze_key = settings.key(settings.bronze_prefix, dataset, f"source_date={source_date}", "part-0000.parquet")
    bronze_bytes = _to_parquet(valid)
    storage.write_bytes(bronze_key, bronze_bytes)

    quarantine_key = settings.key(settings.quarantine_prefix, dataset, f"source_date={source_date}", "quarantine-0000.jsonl")
    quarantine_payload = "".join(
        q.model_dump_json() + "\n" for q in quarantined
    ).encode("utf-8")
    storage.write_bytes(quarantine_key, quarantine_payload)

    quarantine_counts: dict[str, int] = {}
    for q in quarantined:
        quarantine_counts[q.reason_code] = quarantine_counts.get(q.reason_code, 0) + 1

    manifest = {
        "dataset": dataset,
        "source_date": source_date,
        "input_key": input_key,
        "input_sha256": sha256_hex(raw_bytes),
        "bronze_key": bronze_key,
        "bronze_sha256": sha256_hex(bronze_bytes),
        "quarantine_key": quarantine_key,
        "rows_total": len(rows),
        "rows_valid": len(valid),
        "rows_quarantined": len(quarantined),
        "quarantine_counts": quarantine_counts,
    }
    manifest_key = settings.key(settings.manifests_prefix, dataset, f"source_date={source_date}", "manifest.json")
    manifest_bytes = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8")
    storage.write_bytes(manifest_key, manifest_bytes)

    duration_ms = int((time.monotonic() - started) * 1000)
    log.info(
        "ingestion.completed",
        extra={
            "event": "ingestion.completed",
            "dataset": dataset,
            "source_date": source_date,
            "rows_total": len(rows),
            "rows_valid": len(valid),
            "rows_quarantined": len(quarantined),
            "duration_ms": duration_ms,
        },
    )
    return IngestResult(
        source_date=source_date,
        input_key=input_key,
        bronze_key=bronze_key,
        quarantine_key=quarantine_key,
        manifest_key=manifest_key,
        manifest_sha256=sha256_hex(manifest_bytes),
        rows_total=len(rows),
        rows_valid=len(valid),
        rows_quarantined=len(quarantined),
        quarantine_counts=quarantine_counts,
    )


def _to_parquet(valid: list[ServiceEvent]) -> bytes:
    if not valid:
        table = EVENT_SCHEMA.empty_table()
    else:
        table = pa.Table.from_pylist(
            [e.model_dump(exclude={"source_date"}) for e in valid],
            schema=EVENT_SCHEMA,
        )
    sink = pa.BufferOutputStream()
    pq.write_table(table, sink)
    return sink.getvalue().to_pybytes()
