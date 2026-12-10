"""Data contracts for the programme-performance domain.

A record either satisfies its contract or is quarantined with a
machine-readable reason_code. Contracts are the first quality gate: nothing
invalid ever reaches bronze. `validate_row` is the single source of truth for
validation; the generator uses it to compute ground-truth aggregates and the
ingestion layer uses it per record, so tests can never drift from behaviour.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel, Field

VALID_REGIONS = frozenset(
    {
        "nairobi", "central", "coast", "eastern",
        "rift_valley", "western", "north_eastern",
    }
)
VALID_SERVICE_TYPES = frozenset(
    {"health_outreach", "water_point_maintenance", "education_support"}
)

CSV_COLUMNS = (
    "event_id", "programme_id", "region", "district", "service_type",
    "event_date", "beneficiaries_reached", "target_beneficiaries",
    "completed", "days_to_complete", "source_date",
)


class ContractError(ValueError):
    """A raw record violated its data contract."""

    def __init__(self, reason_code: str, detail: str):
        super().__init__(f"{reason_code}: {detail}")
        self.reason_code = reason_code
        self.detail = detail


class ServiceEvent(BaseModel):
    """Typed contract for one service-delivery event (grain: one event)."""

    event_id: str = Field(min_length=1)
    programme_id: str = Field(min_length=1)
    region: str
    district: str
    service_type: str
    event_date: date
    beneficiaries_reached: int = Field(ge=0)
    target_beneficiaries: int = Field(ge=0)
    completed: bool
    days_to_complete: Optional[int] = Field(default=None, ge=0)
    source_date: date


class QuarantinedRecord(BaseModel):
    """An invalid raw record, preserved verbatim with its failure reason."""

    reason_code: str
    detail: str
    source_file: str
    raw: dict[str, Optional[str]]


def _parse_int(name: str, value: Optional[str]) -> int:
    try:
        return int((value or "").strip())
    except (TypeError, ValueError):
        raise ContractError("bad_int", f"{name} is not an integer: {value!r}")


def _parse_date(name: str, value: Optional[str]) -> date:
    try:
        return date.fromisoformat((value or "").strip())
    except (TypeError, ValueError):
        raise ContractError("bad_date", f"{name} is not an ISO date: {value!r}")


def validate_row(raw: dict[str, Optional[str]]) -> ServiceEvent:
    """Validate one raw CSV row and return the typed contract instance."""
    event_id = (raw.get("event_id") or "").strip()
    programme_id = (raw.get("programme_id") or "").strip()
    if not event_id:
        raise ContractError("missing_identifier", "event_id is empty")
    if not programme_id:
        raise ContractError("missing_identifier", "programme_id is empty")

    region = (raw.get("region") or "").strip().lower()
    if region not in VALID_REGIONS:
        raise ContractError("unknown_region", f"region {region!r} is not in the registry")

    service_type = (raw.get("service_type") or "").strip().lower()
    if service_type not in VALID_SERVICE_TYPES:
        raise ContractError("unknown_service_type", f"service_type {service_type!r} is not in the registry")

    reached = _parse_int("beneficiaries_reached", raw.get("beneficiaries_reached"))
    target = _parse_int("target_beneficiaries", raw.get("target_beneficiaries"))
    if reached < 0 or target < 0:
        raise ContractError("bad_range", "beneficiary counts must be >= 0")

    completed_raw = (raw.get("completed") or "").strip().lower()
    if completed_raw not in ("true", "false"):
        raise ContractError("bad_bool", f"completed must be true/false, got {completed_raw!r}")
    completed = completed_raw == "true"

    event_date = _parse_date("event_date", raw.get("event_date"))
    source_date = _parse_date("source_date", raw.get("source_date"))

    days_raw = (raw.get("days_to_complete") or "").strip()
    if days_raw:
        days = _parse_int("days_to_complete", days_raw)
        if days < 0:
            raise ContractError("bad_range", "days_to_complete must be >= 0")
    else:
        days = None
    if completed and days is None:
        raise ContractError("missing_completion_days", "completed=true requires days_to_complete")

    district = (raw.get("district") or "").strip()
    if not district:
        raise ContractError("missing_identifier", "district is empty")

    return ServiceEvent(
        event_id=event_id,
        programme_id=programme_id,
        region=region,
        district=district,
        service_type=service_type,
        event_date=event_date,
        beneficiaries_reached=reached,
        target_beneficiaries=target,
        completed=completed,
        days_to_complete=days,
        source_date=source_date,
    )


def summarize_valid(valid: list[ServiceEvent]) -> dict:
    """Ground-truth aggregates over contract-valid, de-duplicated events."""
    by_region: dict[str, int] = {}
    by_service: dict[str, int] = {}
    for e in valid:
        by_region[e.region] = by_region.get(e.region, 0) + e.beneficiaries_reached
        by_service[e.service_type] = by_service.get(e.service_type, 0) + e.beneficiaries_reached
    total = sum(e.beneficiaries_reached for e in valid)
    completed = sum(1 for e in valid if e.completed)
    return {
        "rows_valid": len(valid),
        "total_beneficiaries": total,
        "completed_events": completed,
        "completion_rate": round(completed / len(valid), 6) if valid else 0.0,
        "beneficiaries_by_region": by_region,
        "beneficiaries_by_service_type": by_service,
    }
