"""Deterministic synthetic programme-performance data.

Seeded (default seed=42) so every environment reproduces identical inputs and
the same ground-truth aggregates used by the automated tests and RESULTS.md.
A fixed set of malformed rows is injected to prove the quarantine path works;
their expected counts are part of the returned bundle.

Data policy: no personal data, no scraped content - fully synthetic records in
the shared portfolio domain (programme performance and service delivery).
"""
from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from .contracts import CSV_COLUMNS, ServiceEvent, summarize_valid, validate_row

REGION_DISTRICTS: dict[str, tuple[str, ...]] = {
    "nairobi": ("starehe", "kibra", "westlands"),
    "central": ("nyeri", "thika", "karatina"),
    "coast": ("mombasa_island", "kilifi", "malindi"),
    "eastern": ("machakos", "embu", "meru"),
    "rift_valley": ("nakuru_town", "eldoret", "naivasha"),
    "western": ("kakamega", "bungoma", "busia"),
    "north_eastern": ("garissa_town", "wajir", "mandera"),
}

PROGRAMMES: tuple[tuple[str, str], ...] = (
    ("PRG-001", "Integrated Health Outreach"),
    ("PRG-002", "Rural Water Systems Maintenance"),
    ("PRG-003", "Education Access Support"),
    ("PRG-004", "Nutrition Surveillance"),
    ("PRG-005", "Resilient Livelihoods"),
    ("PRG-006", "WASH Acceleration"),
    ("PRG-007", "Child Protection Services"),
    ("PRG-008", "Shelter and Settlement"),
)

SERVICE_TYPES = ("health_outreach", "water_point_maintenance", "education_support")

# Fixed anomaly injection plan: (count, kind)
ANOMALY_PLAN = (
    ("missing_identifier", 5),
    ("unknown_region", 5),
    ("bad_range", 5),
    ("bad_int", 5),
    ("bad_bool", 4),
    ("missing_completion_days", 4),
)
DUPLICATE_COUNT = 6


def month_starts(start: date, months: int) -> list[date]:
    out: list[date] = []
    year, month = start.year, start.month
    for _ in range(months):
        out.append(date(year, month, 1))
        month += 1
        if month == 13:
            month, year = 1, year + 1
    return out


@dataclass
class DatasetBundle:
    rows: list[dict[str, str]]
    raw_keys: list[str]
    expected: dict = field(default_factory=dict)


def _valid_rows(rng: random.Random, months: int, per_month: int) -> list[dict[str, str]]:
    regions = list(REGION_DISTRICTS)
    rows: list[dict[str, str]] = []
    for month_first_day in month_starts(date(2025, 1, 1), months):
        source_date = month_first_day.isoformat()
        for _ in range(per_month):
            region = rng.choice(regions)
            district = rng.choice(REGION_DISTRICTS[region])
            programme_id, _programme_name = rng.choice(PROGRAMMES)
            service_type = rng.choice(SERVICE_TYPES)
            event_date = month_first_day + timedelta(days=rng.randint(0, 27))
            target = rng.randint(50, 400)
            reached = rng.randint(int(target * 0.5), target)
            completed = rng.random() < 0.85
            days = str(rng.randint(1, 21)) if completed else ""
            rows.append(
                {
                    "event_id": f"EVT-{source_date[:7]}-{rng.randrange(10_000_000):08d}",
                    "programme_id": programme_id,
                    "region": region,
                    "district": district,
                    "service_type": service_type,
                    "event_date": event_date.isoformat(),
                    "beneficiaries_reached": str(reached),
                    "target_beneficiaries": str(target),
                    "completed": "true" if completed else "false",
                    "days_to_complete": days,
                    "source_date": source_date,
                }
            )
    return rows


def _mutated_copy(row: dict[str, str], **overrides) -> dict[str, str]:
    bad = dict(row)
    bad.update({k: str(v) for k, v in overrides.items()})
    return bad


def _anomaly_rows(rng: random.Random, rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Build the fixed set of malformed rows, each matching one reason_code."""
    anomalies: list[dict[str, str]] = []
    template = rows[0]
    for kind, count in ANOMALY_PLAN:
        for i in range(count):
            if kind == "missing_identifier":
                anomalies.append(_mutated_copy(template, event_id=""))
            elif kind == "unknown_region":
                anomalies.append(_mutated_copy(template, region=f"atlantis_{i}"))
            elif kind == "bad_range":
                anomalies.append(_mutated_copy(template, beneficiaries_reached="-7"))
            elif kind == "bad_int":
                anomalies.append(_mutated_copy(template, beneficiaries_reached="many"))
            elif kind == "bad_bool":
                anomalies.append(_mutated_copy(template, completed="maybe"))
            elif kind == "missing_completion_days":
                anomalies.append(_mutated_copy(template, completed="true", days_to_complete=""))
    rng.shuffle(anomalies)
    return anomalies


def _duplicate_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    """Exact re-postings of valid rows; the second copy must be quarantined."""
    return [dict(rows[i]) for i in range(DUPLICATE_COUNT)]


def rows_to_csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def build_dataset(
    storage,
    settings,
    seed: int = 42,
    months: int = 12,
    per_month: int = 250,
) -> DatasetBundle:
    """Generate rows, write raw CSVs into the lake raw zone, return the bundle.

    One raw file per source_date (monthly batch). `storage` is any object with
    write_bytes(key, data), so the same call works locally and against S3/MinIO.
    """
    rng = random.Random(seed)
    valid = _valid_rows(rng, months, per_month)
    anomalies = _anomaly_rows(rng, valid)
    duplicates = _duplicate_rows(valid)
    rows = valid + anomalies + duplicates

    raw_keys: list[str] = []
    by_source_date: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        by_source_date.setdefault(row["source_date"], []).append(row)
    for source_date in sorted(by_source_date):
        key = settings.key(settings.raw_prefix, "service_events", f"source_date={source_date}", "part-0000.csv")
        storage.write_bytes(key, rows_to_csv(by_source_date[source_date]).encode("utf-8"))
        raw_keys.append(key)

    # Ground truth: replay the exact ingestion contract (validate + dedupe) so
    # tests assert against what the pipeline is required to produce.
    valid_events: list[ServiceEvent] = []
    quarantine_counts: dict[str, int] = {}
    seen: set[str] = set()
    for row in rows:
        try:
            event = validate_row(row)
        except Exception as exc:  # ContractError from contracts
            reason = getattr(exc, "reason_code", "unknown")
            quarantine_counts[reason] = quarantine_counts.get(reason, 0) + 1
            continue
        if event.event_id in seen:
            quarantine_counts["duplicate_event_id"] = quarantine_counts.get("duplicate_event_id", 0) + 1
            continue
        seen.add(event.event_id)
        valid_events.append(event)

    expected = {
        "rows_total": len(rows),
        "rows_quarantined": len(rows) - len(valid_events),
        "quarantine_counts": quarantine_counts,
        **summarize_valid(valid_events),
    }
    return DatasetBundle(rows=rows, raw_keys=raw_keys, expected=expected)
