"""Shared fixtures: isolated lake, deterministic dataset, ingest helpers."""
from __future__ import annotations

import pytest

from cdp.config import get_settings
from cdp.generator import build_dataset
from cdp.ingest import run_ingest
from cdp.stores import LocalStorage


@pytest.fixture
def settings(tmp_path):
    return get_settings({"CDP_LAKE_ROOT": str(tmp_path / "lake")})


@pytest.fixture
def storage(settings):
    return LocalStorage(settings.lake_root)


@pytest.fixture
def dataset(settings, storage):
    """Two monthly batches (~234 rows incl. 34 expected quarantines)."""
    return build_dataset(storage, settings, months=2, per_month=100)


@pytest.fixture
def ingested(settings, storage, dataset):
    source_dates = [k.split("source_date=")[1].split("/")[0] for k in dataset.raw_keys]
    results = [run_ingest(sd, settings, storage) for sd in source_dates]
    return results
