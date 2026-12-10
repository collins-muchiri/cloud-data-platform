"""Profile-aware configuration.

CDP_PROFILE=local (default) -> filesystem lake root with an S3-shaped key
layout, so the same code runs against a MinIO container or a plain directory.
CDP_PROFILE=aws             -> S3 buckets managed by infra/terraform.

No credentials are ever read from code; only from the environment (or an AWS
profile), matching the least-privilege security stance.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

PROFILES = ("local", "aws")


@dataclass(frozen=True)
class Settings:
    profile: str
    lake_root: Path  # local: filesystem path; aws: s3://<bucket>
    raw_prefix: str = "raw"
    bronze_prefix: str = "bronze"
    quarantine_prefix: str = "quarantine"
    manifests_prefix: str = "manifests"

    @property
    def is_aws(self) -> bool:
        return self.profile == "aws"

    def key(self, *parts: str) -> str:
        """Build a lake key, e.g. bronze/service_events/source_date=2025-01-01/part-0000.parquet."""
        return "/".join(p.strip("/") for p in parts if p)


def get_settings(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ) if env is None else dict(env)
    profile = env.get("CDP_PROFILE", "local").strip().lower()
    if profile not in PROFILES:
        raise ValueError(f"CDP_PROFILE must be one of {PROFILES}, got {profile!r}")
    if profile == "aws":
        bucket = env.get("CDP_S3_BUCKET", "").strip()
        if not bucket:
            raise ValueError("CDP_S3_BUCKET is required when CDP_PROFILE=aws")
        lake_root = Path(f"s3://{bucket}")
    else:
        lake_root = Path(env.get("CDP_LAKE_ROOT", "data/lake"))
    return Settings(profile=profile, lake_root=lake_root)


def s3_client():
    """Build a boto3 S3 client. MinIO-compatible when CDP_S3_ENDPOINT is set."""
    import boto3

    endpoint = os.environ.get("CDP_S3_ENDPOINT", "").strip() or None
    region = os.environ.get("AWS_REGION", "eu-west-1")
    if endpoint:
        return boto3.client("s3", endpoint_url=endpoint, region_name=region)
    return boto3.client("s3", region_name=region)
