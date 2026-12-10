"""cdp: production-grade cloud data platform.

One codebase, two execution profiles:
- local  : filesystem/MinIO-compatible lake + DuckDB (default, zero cloud spend)
- aws    : S3 + Glue Catalog + Athena (deployed via infra/terraform)

The profile is selected with CDP_PROFILE=local|aws; every other module is
profile-agnostic.
"""

__version__ = "0.1.0"
