from __future__ import annotations
import argparse
import json
import logging
from pathlib import Path
from cloud_platform.ingest import ingest_csv

def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and ingest programme service data.")
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("ingest", help="Ingest CSV into local bronze/quarantine folders and optionally S3.")
    command.add_argument("--source", type=Path, required=True)
    command.add_argument("--output-dir", type=Path, default=Path("output"))
    command.add_argument("--s3-bucket", default=None)
    command.add_argument("--aws-region", default="eu-west-1")
    args = parser.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    result = ingest_csv(args.source, args.output_dir, args.s3_bucket, args.aws_region)
    print(json.dumps(result.__dict__, indent=2))
    if result.quarantined_rows:
        raise SystemExit(2)

if __name__ == "__main__":
    main()
