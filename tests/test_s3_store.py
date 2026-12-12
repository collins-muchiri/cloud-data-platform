"""S3 storage tests (moto): same pipeline, same bytes, local vs S3."""
from __future__ import annotations

import json

import pytest
from moto import mock_aws

from cdp.config import get_settings
from cdp.generator import build_dataset
from cdp.ingest import run_ingest
from cdp.stores import LocalStorage, S3Storage

BUCKET = "cdp-test-lake"


@pytest.fixture
def aws_storage(monkeypatch):
    with mock_aws():
        import boto3

        boto3.client("s3", region_name="eu-west-1").create_bucket(
            Bucket=BUCKET, CreateBucketConfiguration={"LocationConstraint": "eu-west-1"}
        )
        yield S3Storage(BUCKET)


def _source_dates(bundle):
    return [k.split("source_date=")[1].split("/")[0] for k in bundle.raw_keys]


def test_s3_roundtrip(aws_storage):
    aws_storage.write_bytes("smoke/hello.txt", b"hello")
    assert aws_storage.read_bytes("smoke/hello.txt") == b"hello"
    assert aws_storage.exists("smoke/hello.txt")
    assert aws_storage.list_prefix("smoke/") == ["smoke/hello.txt"]
    assert aws_storage.uri("smoke/hello.txt") == f"s3://{BUCKET}/smoke/hello.txt"


def test_ingest_to_s3_matches_local_bytes(tmp_path, aws_storage):
    """Determinism across stores: identical manifests locally and on S3."""
    local_settings = get_settings({"CDP_LAKE_ROOT": str(tmp_path / "lake")})
    local_storage = LocalStorage(local_settings.lake_root)
    local_bundle = build_dataset(local_storage, local_settings, months=2, per_month=80)

    aws_settings = get_settings({"CDP_PROFILE": "aws", "CDP_S3_BUCKET": BUCKET})
    aws_bundle = build_dataset(aws_storage, aws_settings, months=2, per_month=80)
    assert local_bundle.rows == aws_bundle.rows

    local_shas = {}
    aws_shas = {}
    for source_date in _source_dates(local_bundle):
        result = run_ingest(source_date, local_settings, local_storage)
        local_shas[source_date] = result.manifest_sha256
    for source_date in _source_dates(aws_bundle):
        result = run_ingest(source_date, aws_settings, aws_storage)
        aws_shas[source_date] = result.manifest_sha256

    assert local_shas == aws_shas

    manifest = json.loads(aws_storage.read_bytes(
        f"manifests/service_events/source_date={_source_dates(aws_bundle)[0]}/manifest.json"
    ))
    assert manifest["bronze_key"].startswith("bronze/service_events/source_date=")


def test_aws_settings_require_bucket():
    with pytest.raises(ValueError, match="CDP_S3_BUCKET"):
        get_settings({"CDP_PROFILE": "aws"})
