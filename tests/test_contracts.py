"""Contract tests: each malformed input maps to exactly the right reason code."""
from __future__ import annotations

import pytest

from cdp.contracts import ContractError, validate_row

GOOD_ROW = {
    "event_id": "EVT-TEST-0001",
    "programme_id": "PRG-001",
    "region": "nairobi",
    "district": "starehe",
    "service_type": "health_outreach",
    "event_date": "2025-01-05",
    "beneficiaries_reached": "120",
    "target_beneficiaries": "200",
    "completed": "true",
    "days_to_complete": "9",
    "source_date": "2025-01-01",
}


def _row(**overrides):
    row = dict(GOOD_ROW)
    row.update({k: str(v) for k, v in overrides.items()})
    return row


def test_valid_row_passes():
    event = validate_row(_row())
    assert event.event_id == "EVT-TEST-0001"
    assert event.beneficiaries_reached == 120
    assert event.completed is True
    assert event.days_to_complete == 9


def test_missing_identifier():
    with pytest.raises(ContractError) as err:
        validate_row(_row(event_id=""))
    assert err.value.reason_code == "missing_identifier"


def test_unknown_region():
    with pytest.raises(ContractError) as err:
        validate_row(_row(region="atlantis"))
    assert err.value.reason_code == "unknown_region"


def test_unknown_service_type():
    with pytest.raises(ContractError) as err:
        validate_row(_row(service_type="yoga"))
    assert err.value.reason_code == "unknown_service_type"


def test_bad_int():
    with pytest.raises(ContractError) as err:
        validate_row(_row(beneficiaries_reached="many"))
    assert err.value.reason_code == "bad_int"


def test_bad_range():
    with pytest.raises(ContractError) as err:
        validate_row(_row(beneficiaries_reached="-7"))
    assert err.value.reason_code == "bad_range"


def test_bad_bool():
    with pytest.raises(ContractError) as err:
        validate_row(_row(completed="maybe"))
    assert err.value.reason_code == "bad_bool"


def test_bad_date():
    with pytest.raises(ContractError) as err:
        validate_row(_row(event_date="05/01/2025"))
    assert err.value.reason_code == "bad_date"


def test_missing_completion_days():
    with pytest.raises(ContractError) as err:
        validate_row(_row(completed="true", days_to_complete=""))
    assert err.value.reason_code == "missing_completion_days"


def test_region_normalised_to_lowercase():
    event = validate_row(_row(region="NAIROBI"))
    assert event.region == "nairobi"
