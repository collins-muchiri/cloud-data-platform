from __future__ import annotations
import csv
import hashlib
import json
import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from cloud_platform.contracts import REQUIRED_COLUMNS, normalize_record

LOGGER = logging.getLogger("cloud_platform.ingest")

@dataclass
class IngestionResult:
    source: str
    checksum_sha256: str
    accepted_rows: int
    quarantined_rows: int
    data_paths: list[str]
    quarantine_path: str | None
    manifest_path: str
    already_processed: bool

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def _write_csv_atomic(path: Path, rows: list[dict[str, str]], fields: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(path)

def ingest_csv(source: Path, output_dir: Path, s3_bucket: str | None = None,
               aws_region: str = "eu-west-1") -> IngestionResult:
    source, output_dir = source.expanduser().resolve(), output_dir.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    checksum = sha256_file(source)
    manifest_dir = output_dir / "manifests"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"{checksum}.json"
    if manifest_path.exists():
        previous = json.loads(manifest_path.read_text(encoding="utf-8"))
        return IngestionResult(str(source), checksum, previous["accepted_rows"],
            previous["quarantined_rows"], previous["data_paths"], previous.get("quarantine_path"),
            str(manifest_path), True)

    accepted_by_month: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    rejected: list[dict[str, str]] = []
    with source.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        missing = [column for column in REQUIRED_COLUMNS if column not in (reader.fieldnames or [])]
        if missing:
            raise ValueError(f"Source is missing required columns: {', '.join(missing)}")
        for line_number, raw in enumerate(reader, start=2):
            normalized, error = normalize_record(raw, line_number)
            if error:
                rejected.append({"source_line": str(line_number), "reason": error,
                    **{key: str(raw.get(key, "")) for key in (reader.fieldnames or [])}})
            elif normalized:
                year, month, _ = normalized["delivered_date"].split("-")
                accepted_by_month[(year, month)].append(normalized)

    data_paths: list[str] = []
    for (year, month), rows in sorted(accepted_by_month.items()):
        relative = Path("bronze") / f"delivered_year={year}" / f"delivered_month={month}" / f"service_delivery-{checksum[:12]}.csv"
        target = output_dir / relative
        _write_csv_atomic(target, rows, list(REQUIRED_COLUMNS))
        data_paths.append(str(target))

    quarantine_path: Path | None = None
    if rejected:
        quarantine_path = output_dir / "quarantine" / f"rejected-{checksum[:12]}.csv"
        fields = list(dict.fromkeys(["source_line", "reason", *rejected[0].keys()]))
        _write_csv_atomic(quarantine_path, rejected, fields)

    manifest: dict[str, Any] = {
        "source": source.name, "checksum_sha256": checksum,
        "accepted_rows": sum(len(rows) for rows in accepted_by_month.values()),
        "quarantined_rows": len(rejected), "data_paths": data_paths,
        "quarantine_path": str(quarantine_path) if quarantine_path else None,
        "processed_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "completed_with_quarantine" if rejected else "completed",
    }
    if s3_bucket:
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("Install AWS dependencies with: pip install -e '.[aws]'") from exc
        client = boto3.client("s3", region_name=aws_region)
        uris = []
        for local_path in data_paths:
            path = Path(local_path)
            key = path.relative_to(output_dir).as_posix()
            client.upload_file(str(path), s3_bucket, key, ExtraArgs={"ServerSideEncryption": "AES256"})
            uris.append(f"s3://{s3_bucket}/{key}")
        manifest["s3_data_uris"] = uris
        if quarantine_path:
            key = quarantine_path.relative_to(output_dir).as_posix()
            client.upload_file(str(quarantine_path), s3_bucket, key, ExtraArgs={"ServerSideEncryption": "AES256"})
            manifest["s3_quarantine_uri"] = f"s3://{s3_bucket}/{key}"

    temp_manifest = manifest_path.with_suffix(".json.tmp")
    temp_manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    temp_manifest.replace(manifest_path)
    LOGGER.info("ingestion_complete", extra={"accepted_rows": manifest["accepted_rows"],
        "quarantined_rows": len(rejected), "checksum": checksum, "bucket": s3_bucket or "local"})
    return IngestionResult(str(source), checksum, manifest["accepted_rows"], len(rejected),
        data_paths, str(quarantine_path) if quarantine_path else None, str(manifest_path), False)
