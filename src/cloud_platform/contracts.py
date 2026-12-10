from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

REQUIRED_COLUMNS = (
    "delivery_id",
    "programme_code",
    "geography_code",
    "partner_code",
    "delivered_date",
    "service_type",
    "quantity",
    "unit_cost",
    "status",
)
ALLOWED_STATUS = {"completed", "delayed", "planned"}


def normalize_record(raw: dict[str, Any], line_number: int) -> tuple[dict[str, str] | None, str | None]:
    missing = [column for column in REQUIRED_COLUMNS if column not in raw]
    if missing:
        return None, f"missing columns: {', '.join(missing)}"

    row = {key: str(raw.get(key, "")).strip() for key in REQUIRED_COLUMNS}
    if not row["delivery_id"]:
        return None, "delivery_id is required"
    if not row["programme_code"] or not row["geography_code"] or not row["partner_code"]:
        return None, "programme, geography and partner codes are required"
    if not row["service_type"]:
        return None, "service_type is required"
    try:
        row["delivered_date"] = date.fromisoformat(row["delivered_date"]).isoformat()
    except ValueError:
        return None, "delivered_date must be YYYY-MM-DD"
    try:
        quantity = int(row["quantity"])
        unit_cost = Decimal(row["unit_cost"])
        if quantity < 0 or unit_cost < 0:
            return None, "quantity and unit_cost must be non-negative"
    except (ValueError, InvalidOperation):
        return None, "quantity must be an integer and unit_cost must be numeric"
    row["quantity"] = str(quantity)
    row["unit_cost"] = f"{unit_cost:.2f}"
    row["status"] = row["status"].lower()
    if row["status"] not in ALLOWED_STATUS:
        return None, f"status must be one of {sorted(ALLOWED_STATUS)}"
    return row, None
