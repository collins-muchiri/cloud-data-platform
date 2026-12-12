"""Query facade: DuckDB locally, Athena on AWS.

Both engines answer the same SQL over the bronze partitioned Parquet. The
local engine registers the bronze layout as a hive-partitioned view; the AWS
engine issues Athena queries and polls for results. Only the engine differs -
downstream code (and the dbt models) stay profile-agnostic.
"""
from __future__ import annotations

import time
from typing import Protocol

from .config import Settings
from .logging_utils import get_logger

log = get_logger("cdp.query")


class QueryEngine(Protocol):
    def sql(self, query: str) -> list[tuple]: ...


class DuckDBEngine:
    """Local engine over the bronze Parquet layout (hive-partitioned)."""

    def __init__(self, settings: Settings):
        import duckdb

        self.settings = settings
        self.con = duckdb.connect()
        pattern = str(settings.lake_root / settings.bronze_prefix / "service_events" / "**" / "*.parquet")
        self.con.execute(
            f"""
            CREATE VIEW bronze_service_events AS
            SELECT * FROM read_parquet('{pattern}', hive_partitioning = true)
            """
        )

    def sql(self, query: str) -> list[tuple]:
        return self.con.execute(query).fetchall()


class AthenaEngine:
    """AWS Athena engine (requires the Terraform-deployed workgroup)."""

    def __init__(self, settings: Settings, database: str, workgroup: str, output_location: str):
        import boto3

        self.settings = settings
        self.database = database
        self.workgroup = workgroup
        self.output_location = output_location
        self.client = boto3.client("athena")

    def sql(self, query: str, max_polls: int = 120, poll_interval_s: float = 1.0) -> list[tuple]:
        started = self.client.start_query_execution(
            QueryString=query,
            QueryExecutionContext={"Database": self.database},
            WorkGroup=self.workgroup,
            ResultConfiguration={"OutputLocation": self.output_location},
        )["QueryExecutionId"]
        for _ in range(max_polls):
            status = self.client.get_query_execution(QueryExecutionId=started)["QueryExecution"]["Status"]
            state = status["State"]
            if state == "SUCCEEDED":
                break
            if state in ("FAILED", "CANCELLED"):
                raise RuntimeError(f"Athena query {started} ended in state {state}: {status.get('StateChangeReason')}")
            time.sleep(poll_interval_s)
        else:
            raise TimeoutError(f"Athena query {started} did not finish in {max_polls} polls")

        rows: list[tuple] = []
        paginator = self.client.get_paginator("get_query_results")
        for i, page in enumerate(paginator.paginate(QueryExecutionId=started)):
            if i == 0:
                continue  # skip header row
            rows.append(tuple(field.get("VarCharValue") for field in row["Data"]) for row in page["ResultSet"]["Rows"])
        log.info("athena.query.completed", extra={"event": "athena.query.completed", "run_id": started})
        return rows


def get_engine(settings: Settings, **aws_kwargs) -> QueryEngine:
    if settings.is_aws:
        return AthenaEngine(settings, **aws_kwargs)
    return DuckDBEngine(settings)
