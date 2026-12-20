# cloud-data-platform — Code Implementation Guide (AWS build-out)

Applies to the existing repository (the local ingestion slice in `src/cloud_platform/` stays as-is; `ingest.py` already supports the S3 upload path). Section B1 provisions infrastructure, B2 registers the catalog, B3 moves dbt onto Athena, B4–B6 add observability/orchestration/CI-CD, B7 closes the BI reconciliation gate.

## B1 — Terraform baseline (PR `feature/terraform-baseline`)

### `infra/terraform/providers.tf` (new)

```hcl
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
  }
}

provider "aws" {
  region = var.aws_region
  default_tags {
    tags = {
      Project   = "cloud-data-platform"
      ManagedBy = "terraform"
    }
  }
}
```

### `infra/terraform/variables.tf` (new)

```hcl
variable "aws_region" {
  description = "AWS region for all resources."
  type        = string
  default     = "eu-west-1"
}

variable "project" {
  description = "Project name used for resource naming."
  type        = string
  default     = "cloud-data-platform"
}

variable "budget_limit_usd" {
  description = "Monthly AWS budget limit in USD."
  type        = number
  default     = 20
}

variable "notify_email" {
  description = "Email address for pipeline and budget notifications."
  type        = string
}

variable "pipeline_schedule_cron" {
  description = "EventBridge Scheduler cron expression for the weekly pipeline run."
  type        = string
  default     = "cron(0 06 ? * MON *)"
}

variable "vpc_subnet_ids" {
  description = "Subnet IDs for the Fargate task (default VPC subnets are acceptable for the course)."
  type        = list(string)
}

variable "security_group_id" {
  description = "Security group ID for the Fargate task."
  type        = string
}
```

### `infra/terraform/main.tf` (new)

```hcl
# ---------------------------------------------------------------- storage
resource "aws_s3_bucket" "bronze" {
  bucket = "${var.project}-${data.aws_caller_identity.current.account_id}-bronze"
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket_versioning" "bronze" {
  bucket = aws_s3_bucket.bronze.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "bronze" {
  bucket = aws_s3_bucket.bronze.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "bronze" {
  bucket                  = aws_s3_bucket.bronze.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "bronze" {
  bucket = aws_s3_bucket.bronze.id
  rule {
    id     = "quarantine-cleanup"
    status = "Enabled"
    filter {
      prefix = "quarantine/"
    }
    expiration {
      days = 90
    }
  }
}

# ---------------------------------------------------------------- catalog
resource "aws_glue_catalog_database" "analytics" {
  name        = "programme_analytics"
  description = "Bronze/staging/gold catalog for the programme analytics domain."
}

resource "aws_glue_crawler" "bronze" {
  name          = "${var.project}-bronze-crawler"
  database_name = aws_glue_catalog_database.analytics.name
  role          = aws_iam_role.crawler.arn

  s3_target {
    path = "s3://${aws_s3_bucket.bronze.bucket}/bronze/"
  }

  schema_change_policy {
    update_behavior = "UPDATE_IN_PLACE"
    delete_behavior = "LOG"
  }
}

# ---------------------------------------------------------------- query
resource "aws_athena_workgroup" "analytics" {
  name        = "${var.project}-workgroup"
  description = "Workgroup with a per-query scan limit for cost control."

  configuration {
    result_configuration {
      output_location = "s3://${aws_s3_bucket.bronze.bucket}/athena-results/"
    }
    bytes_scanned_cut_off_per_query = 1073741824 # 1 GiB guardrail
    enforce_workgroup_configuration = true
    publish_cloudwatch_metrics_enabled = true
  }
}

# ---------------------------------------------------------------- notify
resource "aws_sns_topic" "pipeline_events" {
  name = "${var.project}-pipeline-events"
}

resource "aws_sns_topic_subscription" "ops_email" {
  topic_arn = aws_sns_topic.pipeline_events.arn
  protocol  = "email"
  endpoint  = var.notify_email
}
```

### `infra/terraform/iam.tf` (new)

```hcl
# --- crawler: read S3 + write catalog -------------------------------------
resource "aws_iam_role" "crawler" {
  name               = "${var.project}-crawler-role"
  assume_role_policy = data.aws_iam_policy_document.crawler_assume.json
}

data "aws_iam_policy_document" "crawler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["glue.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy_attachment" "crawler_managed" {
  role       = aws_iam_role.crawler.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSGlueServiceRole"
}

resource "aws_iam_role_policy" "crawler_s3" {
  name = "crawler-bronze-read"
  role = aws_iam_role.crawler.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject", "s3:ListBucket"]
      Resource = [aws_s3_bucket.bronze.arn, "${aws_s3_bucket.bronze.arn}/*"]
    }]
  })
}

# --- pipeline task role: least privilege for ingest/validate/dbt ---------
resource "aws_iam_role" "pipeline_task" {
  name               = "${var.project}-pipeline-task-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

data "aws_iam_policy_document" "ecs_task_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "pipeline_task_policy" {
  name = "pipeline-least-privilege"
  role = aws_iam_role.pipeline_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "BronzeBucket"
        Effect = "Allow"
        Action = ["s3:GetObject", "s3:PutObject", "s3:ListBucket", "s3:GetBucketLocation"]
        Resource = [aws_s3_bucket.bronze.arn, "${aws_s3_bucket.bronze.arn}/*"]
      },
      {
        Sid    = "GlueCatalog"
        Effect = "Allow"
        Action = [
          "glue:GetDatabase", "glue:GetTable", "glue:GetTables", "glue:GetPartition",
          "glue:GetPartitions", "glue:BatchCreatePartitions", "glue:BatchUpdatePartitions",
          "glue:StartCrawler", "glue:GetCrawler"
        ]
        Resource = ["*"] # tighten to the database/crawler ARNs after first successful run
      },
      {
        Sid    = "AthenaQueries"
        Effect = "Allow"
        Action = [
          "athena:StartQueryExecution", "athena:GetQueryExecution", "athena:GetQueryResults",
          "athena:StopQueryExecution", "athena:GetWorkGroup", "athena:ListQueryExecutionsByWorkGroup"
        ]
        Resource = [aws_athena_workgroup.analytics.arn]
      },
      {
        Sid    = "PipelineLogs"
        Effect = "Allow"
        Action = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:CreateLogGroup", "logs:GetLogEvents"]
        Resource = ["arn:aws:logs:*:*:log-group:/${var.project}/*"]
      }
    ]
  })
}

resource "aws_iam_role" "ecs_execution" {
  name               = "${var.project}-ecs-execution-role"
  assume_role_policy = data.aws_iam_policy_document.ecs_task_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_execution_managed" {
  role       = aws_iam_role.ecs_execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# --- step functions: launch ECS tasks ------------------------------------
resource "aws_iam_role" "sfn" {
  name               = "${var.project}-sfn-role"
  assume_role_policy = data.aws_iam_policy_document.sfn_assume.json
}

data "aws_iam_policy_document" "sfn_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

resource "aws_iam_role_policy" "sfn_ecs" {
  name = "sfn-run-ecs-task"
  role = aws_iam_role.sfn.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = ["ecs:RunTask", "ecs:StopTask", "ecs:DescribeTasks"]
        Resource = ["*"]
      },
      {
        Effect = "Allow"
        Action = ["iam:PassRole"]
        Resource = [aws_iam_role.pipeline_task.arn, aws_iam_role.ecs_execution.arn]
      },
      {
        Effect = "Allow"
        Action = ["events:PutTargets", "events:PutRule", "events:DescribeRule"]
        Resource = ["*"]
      },
      {
        Effect = "Allow"
        Action = ["states:StartExecution"]
        Resource = ["*"] # used by EventBridge Scheduler; tighten to the state machine ARN after first apply
      },
      {
        Effect = "Allow"
        Action = ["sns:Publish"]
        Resource = [aws_sns_topic.pipeline_events.arn]
      }
    ]
  })
}
```

### `infra/terraform/orchestration.tf` (new)

```hcl
resource "aws_cloudwatch_log_group" "pipeline" {
  name              = "/${var.project}/pipeline"
  retention_in_days = 30
}

resource "aws_ecs_cluster" "pipeline" {
  name = "${var.project}-cluster"
}

resource "aws_ecs_task_definition" "pipeline" {
  family                   = var.project
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.ecs_execution.arn
  task_role_arn            = aws_iam_role.pipeline_task.arn

  container_definitions = jsonencode([
    {
      name      = "pipeline"
      image     = "${aws_ecr_repository.pipeline.repository_url}:latest"
      essential = true
      environment = [
        { name = "S3_BUCKET", value = aws_s3_bucket.bronze.bucket },
        { name = "AWS_REGION", value = var.aws_region },
        { name = "ATHENA_DATABASE", value = aws_glue_catalog_database.analytics.name },
        { name = "ATHENA_WORKGROUP", value = aws_athena_workgroup.analytics.name },
        { name = "QUARANTINE_RATE_THRESHOLD", value = "0.05" },
        { name = "DBT_PROFILES_DIR", value = "/app/dbt" },
        { name = "DBT_S3_STAGING_DIR", value = "s3://${aws_s3_bucket.bronze.bucket}/athena-staging/" },
        { name = "DBT_S3_DATA_DIR", value = "s3://${aws_s3_bucket.bronze.bucket}/gold/" }
      ]
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          awslogs-group         = aws_cloudwatch_log_group.pipeline.name
          awslogs-region        = var.aws_region
          awslogs-stream-prefix = "pipeline"
        }
      }
    }
  ])
}

resource "aws_ecr_repository" "pipeline" {
  name                 = var.project
  image_tag_mutability = "MUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_sfn_state_machine" "pipeline" {
  name     = "${var.project}-pipeline"
  role_arn = aws_iam_role.sfn.arn

  definition = templatefile("${path.module}/../stepfunctions/state_machine.asl.json", {
    cluster_arn       = aws_ecs_cluster.pipeline.arn
    task_definition   = aws_ecs_task_definition.pipeline.arn
    subnet_ids        = jsonencode(var.vpc_subnet_ids)
    security_group_id = var.security_group_id
    topic_arn         = aws_sns_topic.pipeline_events.arn
    log_group         = aws_cloudwatch_log_group.pipeline.name
    region            = var.aws_region
  })
}

resource "aws_scheduler_schedule" "weekly_pipeline" {
  name       = "${var.project}-weekly-run"
  group_name = "default"

  flexible_time_window {
    mode = "OFF"
  }

  schedule_expression = var.pipeline_schedule_cron

  target {
    arn      = aws_sfn_state_machine.pipeline.arn
    role_arn = aws_iam_role.sfn.arn
  }
}

# Alarm: any Step Functions execution that fails alerts the ops email.
resource "aws_cloudwatch_event_rule" "sfn_failures" {
  name        = "${var.project}-sfn-failures"
  description = "Step Functions execution status change to FAILED"

  event_pattern = jsonencode({
    "detail-type" = ["Step Functions Execution Status Change"]
    "source"      = ["aws.states"]
    "detail" = {
      "status"      = ["FAILED"]
      "stateMachineArn" = [aws_sfn_state_machine.pipeline.arn]
    }
  })
}

resource "aws_cloudwatch_event_target" "sfn_failures_sns" {
  rule      = aws_cloudwatch_event_rule.sfn_failures.name
  target_id = "notify-ops"
  arn       = aws_sns_topic.pipeline_events.arn
}

resource "aws_sns_topic_policy" "allow_events" {
  arn = aws_sns_topic.pipeline_events.arn
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "events.amazonaws.com" }
      Action    = "sns:Publish"
      Resource  = aws_sns_topic.pipeline_events.arn
    }]
  })
}
```

### `infra/terraform/budgets.tf` (new)

```hcl
resource "aws_budgets_budget" "monthly" {
  name              = "${var.project}-monthly-budget"
  budget_type       = "COST"
  limit_amount      = tostring(var.budget_limit_usd)
  limit_unit        = "USD"
  time_unit         = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.notify_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.notify_email]
  }
}

output "bronze_bucket" {
  value = aws_s3_bucket.bronze.bucket
}

output "glue_database" {
  value = aws_glue_catalog_database.analytics.name
}

output "athena_workgroup" {
  value = aws_athena_workgroup.analytics.name
}

output "ecr_repository" {
  value = aws_ecr_repository.pipeline.repository_url
}
```

Gate (M1): `terraform fmt && terraform init && terraform validate && terraform plan`. Paste the reviewed plan into the PR description before any `apply` — the repository's release plan forbids blind applies.

## B2 — Glue catalog and Athena validation (PR `feature/athena-catalog`)

### `infra/athena/ddl_service_delivery.sql` (new)

Deterministic external table over the bronze partitions (a crawler run is the alternative; the DDL keeps the schema explicit and reviewable):

```sql
CREATE EXTERNAL TABLE IF NOT EXISTS programme_analytics.service_delivery (
  delivery_id     string,
  programme_code  string,
  geography_code  string,
  partner_code    string,
  delivered_date  string,
  service_type    string,
  quantity        int,
  unit_cost       double,
  status          string
)
PARTITIONED BY (
  delivered_year  string,
  delivered_month string
)
STORED AS TEXTFILE
LOCATION 's3://<BRONZE_BUCKET>/bronze/'
TBLPROPERTIES (
  'skip.header.line.count' = '1',
  'field.delim' = ',',
  'classification' = 'csv'
);

MSCK REPAIR TABLE programme_analytics.service_delivery;
```

### Validation queries (run in the `cloud-data-platform-workgroup`; save query IDs and scanned bytes)

```sql
-- V1: total rows
SELECT count(*) AS total_rows FROM programme_analytics.service_delivery;

-- V2: duplicate natural keys (must be zero)
SELECT delivery_id, count(*) AS n
FROM programme_analytics.service_delivery
GROUP BY delivery_id HAVING count(*) > 1;

-- V3: null profile per column
SELECT
  sum(CASE WHEN delivery_id IS NULL THEN 1 ELSE 0 END)      AS null_delivery_id,
  sum(CASE WHEN delivered_date IS NULL THEN 1 ELSE 0 END)   AS null_delivered_date,
  sum(CASE WHEN quantity IS NULL THEN 1 ELSE 0 END)         AS null_quantity,
  sum(CASE WHEN unit_cost IS NULL THEN 1 ELSE 0 END)        AS null_unit_cost
FROM programme_analytics.service_delivery;

-- V4: partition-pruned month query (record scanned bytes; compare with V1)
SELECT count(*) AS january_rows
FROM programme_analytics.service_delivery
WHERE delivered_year = '2026' AND delivered_month = '01';

-- V5: control totals the dbt gold mart must reproduce
SELECT programme_code, delivered_year, delivered_month,
       count(*) AS delivery_events,
       sum(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_events,
       sum(quantity) AS delivered_quantity,
       sum(quantity * unit_cost) AS total_delivery_value
FROM programme_analytics.service_delivery
GROUP BY 1, 2, 3
ORDER BY 1, 2, 3;
```

Record `DataScannedInBytes` for V1 vs V4 in `docs/RESULTS.md` — that comparison is the partition-pruning evidence.

## B3 — dbt on Athena (PR `feature/dbt-athena`)

### `dbt/profiles.yml.example` (replace)

```yaml
cloud_data_platform:
  target: dev
  outputs:
    dev:
      type: athena
      s3_staging_dir: "{{ env_var('DBT_S3_STAGING_DIR') }}"        # s3://<bucket>/athena-staging/
      s3_data_dir: "{{ env_var('DBT_S3_DATA_DIR') }}"              # s3://<bucket>/gold/
      s3_data_naming: schema_table_unique
      region_name: "{{ env_var('AWS_REGION', 'eu-west-1') }}"
      database: programme_analytics
      schema: analytics
      work_group: cloud-data-platform-workgroup
      threads: 4
```

Install the adapter pinned in `pyproject.toml` (add to `dev` extras): `"dbt-athena>=1.8,<2"`.

### `dbt/models/sources.yml` (replace)

```yaml
version: 2

sources:
  - name: bronze
    description: Glue-cataloged bronze zone over s3://<bucket>/bronze/.
    schema: programme_analytics
    tables:
      - name: service_delivery
        description: One row per service-delivery event; partitioned by delivered_year/delivered_month.
```

### `dbt/models/gold/dim_date.sql` (new)

```sql
-- Conformed date dimension over observed delivery dates (Trino/Athena syntax).
with dates as (
    select distinct delivered_date as date_day
    from {{ ref('stg_service_delivery') }}
)
select
    cast(date_format(date_day, '%Y%m%d') as integer) as date_key,
    date_day,
    year(date_day)  as year,
    month(date_day) as month,
    date_trunc('month', date_day) as reporting_month
from dates
```

### `dbt/models/staging/stg_service_delivery.sql` (replace — partition-aware note added; logic unchanged)

```sql
-- Bronze table is partitioned by delivered_year/delivered_month; any filtered read
-- (backfills, incremental models) must constrain both partition columns so Athena
-- prunes scans. This view intentionally scans all partitions (it is small).
select
    cast(delivery_id as varchar)    as delivery_id,
    cast(programme_code as varchar) as programme_code,
    cast(geography_code as varchar) as geography_code,
    cast(partner_code as varchar)   as partner_code,
    cast(delivered_date as date)    as delivered_date,
    cast(service_type as varchar)   as service_type,
    cast(quantity as integer)       as quantity,
    cast(unit_cost as decimal(12, 2)) as unit_cost,
    cast(status as varchar)         as status,
    cast(quantity as integer) * cast(unit_cost as decimal(12, 2)) as delivery_value
from {{ source('bronze', 'service_delivery') }}
```

### `dbt/models/schema.yml` (replace)

```yaml
version: 2

models:
  - name: stg_service_delivery
    description: Typed staging view over the bronze service_delivery table.
    columns:
      - name: delivery_id
        tests: [not_null, unique]
      - name: delivered_date
        tests: [not_null]
      - name: status
        tests:
          - accepted_values:
              values: ['completed', 'delayed', 'planned']
      - name: quantity
        tests: [not_null, non_negative]
      - name: unit_cost
        tests: [not_null, non_negative]

  - name: dim_date
    description: Conformed date dimension.
    columns:
      - name: date_key
        tests: [not_null, unique]

  - name: mart_programme_performance
    description: Gold analytics mart; grain programme x geography x month.
    columns:
      - name: programme_code
        tests: [not_null]
      - name: delivery_events
        tests: [not_null]
      - name: completion_rate
        tests: [not_null]
```

### `dbt/macros/test_non_negative.sql` (new — identical to Project 2's macro)

```sql
{% test non_negative(model, column_name) %}

select
    *
from {{ model }}
where {{ column_name }} < 0

{% endtest %}
```

Run: `dbt debug && dbt build`. Reconcile `mart_programme_performance` totals against Athena query V5 (B2) — same numbers, same grain, recorded in `docs/RESULTS.md` (consensus decision C8).

## B4 — Observability (PR `feature/observability`)

### `src/cloud_platform/logging_utils.py` (new)

```python
from __future__ import annotations

import json
import logging
import time
import uuid
from contextlib import contextmanager


class JsonFormatter(logging.Formatter):
    """Emit every record as one JSON line so CloudWatch queries stay structured."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts_utc": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "message": record.getMessage(),
        }
        for key, value in getattr(record, "structured", {}).items():
            payload[key] = value
        return json.dumps(payload, sort_keys=True)


def pipeline_logger(run_id: str) -> logging.Logger:
    logger = logging.getLogger("cloud_platform.pipeline")
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.info("pipeline_start", extra={"structured": {"run_id": run_id}})
    return logger


@contextmanager
def timed_stage(logger: logging.Logger, run_id: str, stage: str):
    start = time.monotonic()
    try:
        yield
    except Exception as exc:
        logger.exception(
            "stage_failed",
            extra={"structured": {"run_id": run_id, "stage": stage,
                                  "error": str(exc), "duration_s": round(time.monotonic() - start, 3)}},
        )
        raise
    else:
        logger.info(
            "stage_completed",
            extra={"structured": {"run_id": run_id, "stage": stage,
                                  "duration_s": round(time.monotonic() - start, 3)}},
        )


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]
```

### `src/cloud_platform/validate.py` (new)

```python
from __future__ import annotations

import time
from dataclasses import dataclass

import boto3

CONTROL_QUERIES = {
    "row_count": "SELECT count(*) FROM {database}.service_delivery",
    "duplicate_ids": (
        "SELECT delivery_id, count(*) AS n FROM {database}.service_delivery "
        "GROUP BY delivery_id HAVING count(*) > 1"
    ),
    "null_profile": (
        "SELECT sum(CASE WHEN delivery_id IS NULL THEN 1 ELSE 0 END), "
        "sum(CASE WHEN delivered_date IS NULL THEN 1 ELSE 0 END) "
        "FROM {database}.service_delivery"
    ),
    "pruned_month_rows": (
        "SELECT count(*) FROM {database}.service_delivery "
        "WHERE delivered_year = '{year}' AND delivered_month = '{month}'"
    ),
    "full_scan_rows": "SELECT count(*) FROM {database}.service_delivery",
}


@dataclass
class AthenaResult:
    rows: list[list[str]]
    data_scanned_bytes: int


def athena_query(sql: str, database: str, workgroup: str, region: str,
                 poll_seconds: int = 2, timeout_seconds: int = 120) -> AthenaResult:
    client = boto3.client("athena", region_name=region)
    started = client.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": database},
        ResultConfiguration={"OutputLocation": _output_location(client, workgroup, region)},
        WorkGroup=workgroup,
    )
    query_id = started["QueryExecutionId"]
    deadline = time.time() + timeout_seconds
    while True:
        status = client.get_query_execution(QueryExecutionId=query_id)["QueryExecution"]
        state = status["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        if time.time() > deadline:
            raise TimeoutError(f"Athena query {query_id} timed out")
        time.sleep(poll_seconds)
    if state != "SUCCEEDED":
        raise RuntimeError(f"Athena query {query_id} ended in state {state}: "
                           f"{status['Status'].get('StateChangeReason')}")
    scanned = status["Statistics"].get("DataScannedInBytes", 0)
    paginator = client.get_paginator("get_query_results")
    rows: list[list[str]] = []
    for page in paginator.paginate(QueryExecutionId=query_id):
        for row in page["ResultSet"]["Rows"]:
            rows.append([cell.get("VarCharValue", "") for cell in row.get("Data", [])])
    return AthenaResult(rows=rows, data_scanned_bytes=scanned)


def _output_location(client, workgroup: str, region: str) -> str:
    detail = client.get_work_group(WorkGroup=workgroup)["WorkGroup"]["Configuration"]["ResultConfiguration"]
    return detail["OutputLocation"]


def run_validation(database: str, workgroup: str, region: str) -> dict[str, object]:
    results: dict[str, object] = {}
    full = athena_query(CONTROL_QUERIES["full_scan_rows"].format(database=database), database, workgroup, region)
    results["full_scan_rows"] = int(full.rows[1][0])
    results["full_scan_bytes"] = full.data_scanned_bytes
    duplicates = athena_query(CONTROL_QUERIES["duplicate_ids"].format(database=database), database, workgroup, region)
    results["duplicate_id_groups"] = max(0, len(duplicates.rows) - 1)
    results["pruned_scan_bytes"] = full.data_scanned_bytes  # compare after a month query run
    return results
```

### `scripts/run_pipeline.py` (new — the ECS container entrypoint)

```python
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from cloud_platform.ingest import ingest_csv          # noqa: E402
from cloud_platform.logging_utils import new_run_id, pipeline_logger, timed_stage  # noqa: E402
from cloud_platform.validate import run_validation    # noqa: E402

WORK = Path("/tmp/work")
THRESHOLD = float(os.environ.get("QUARANTINE_RATE_THRESHOLD", "0.05"))


def stage_ingest(logger, run_id: str) -> dict:
    source = Path("/app/data/sample_service_delivery.csv")
    bucket = os.environ["S3_BUCKET"]
    region = os.environ.get("AWS_REGION", "eu-west-1")
    with timed_stage(logger, run_id, "ingest"):
        result = ingest_csv(source, WORK / "bronze", s3_bucket=bucket, aws_region=region)
    logger.info("ingest_summary", extra={"structured": {
        "run_id": run_id, "accepted": result.accepted_rows,
        "quarantined": result.quarantined_rows, "already_processed": result.already_processed}})
    rate = result.quarantined_rows / max(1, result.accepted_rows + result.quarantined_rows)
    if rate > THRESHOLD:
        raise RuntimeError(f"quarantine rate {rate:.2%} exceeded threshold {THRESHOLD:.2%}")
    return {"accepted": result.accepted_rows, "quarantined": result.quarantined_rows}


def stage_validate(logger, run_id: str) -> dict:
    with timed_stage(logger, run_id, "validate"):
        results = run_validation(
            database=os.environ["ATHENA_DATABASE"],
            workgroup=os.environ["ATHENA_WORKGROUP"],
            region=os.environ.get("AWS_REGION", "eu-west-1"),
        )
    if results["duplicate_id_groups"] > 0:
        raise RuntimeError(f"{results['duplicate_id_groups']} duplicate delivery_id groups found in bronze")
    return results


def stage_transform(logger, run_id: str) -> dict:
    with timed_stage(logger, run_id, "dbt_build"):
        run = subprocess.run(["dbt", "build", "--profiles-dir", "/app/dbt"],
                             cwd="/app/dbt", capture_output=True, text=True)
    if run.returncode != 0:
        logger.error("dbt_build_failed", extra={"structured": {"run_id": run_id,
                     "tail": run.stdout[-2000:]}})
        raise RuntimeError("dbt build failed")
    return {"dbt_build": "ok"}


def main() -> int:
    run_id = new_run_id()
    logger = pipeline_logger(run_id)
    summary: dict[str, object] = {"run_id": run_id}
    try:
        summary["ingest"] = stage_ingest(logger, run_id)
        summary["validate"] = stage_validate(logger, run_id)
        summary["transform"] = stage_transform(logger, run_id)
    except Exception as exc:
        logger.error("pipeline_failed", extra={"structured": {"run_id": run_id, "error": str(exc)}})
        return 1
    logger.info("pipeline_completed", extra={"structured": summary})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `Dockerfile` (replace — installs AWS + dbt extras and ships dbt project)

```dockerfile
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml ./
COPY src ./src
COPY dbt ./dbt
COPY scripts ./scripts
COPY data ./data
RUN python -m pip install --no-cache-dir -e ".[aws]" "dbt-athena>=1.8,<2" \
 && cp dbt/profiles.yml.example dbt/profiles.yml

ENTRYPOINT ["python", "scripts/run_pipeline.py"]
```

## B5 — Step Functions state machine (PR `feature/orchestration`)

### `infra/stepfunctions/state_machine.asl.json` (new)

```json
{
  "Comment": "Programme analytics pipeline: ingest -> validate -> transform -> notify.",
  "StartAt": "RunPipeline",
  "States": {
    "RunPipeline": {
      "Type": "Task",
      "Resource": "arn:aws:states:::ecs:runTask.sync",
      "Parameters": {
        "Cluster": "${cluster_arn}",
        "TaskDefinition": "${task_definition}",
        "LaunchType": "FARGATE",
        "NetworkConfiguration": {
          "AwsvpcConfiguration": {
            "Subnets": ${subnet_ids},
            "SecurityGroups": ["${security_group_id}"],
            "AssignPublicIp": "ENABLED"
          }
        },
        "Overrides": {
          "ContainerOverrides": [
            { "Name": "pipeline", "Command": ["python", "scripts/run_pipeline.py"] }
          ]
        }
      },
      "ResultPath": null,
      "Catch": [
        {
          "ErrorEquals": ["States.TaskFailed", "States.ALL"],
          "Next": "NotifyFailure",
          "ResultPath": "$.error"
        }
      ],
      "Next": "NotifySuccess"
    },
    "NotifySuccess": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "${topic_arn}",
        "Subject": "[cloud-data-platform] pipeline run succeeded",
        "Message": "Pipeline run succeeded. Logs: CloudWatch log group ${log_group}."
      },
      "End": true
    },
    "NotifyFailure": {
      "Type": "Task",
      "Resource": "arn:aws:states:::sns:publish",
      "Parameters": {
        "TopicArn": "${topic_arn}",
        "Subject": "[cloud-data-platform] pipeline run FAILED",
        "Message.$": "States.Format('Run failed with error: {}', $.error.Cause)"
      },
      "End": true
    }
  }
}
```

Terraform renders the placeholders via `templatefile(...)` in `orchestration.tf` (already wired in B1). After the first apply: trigger the state machine manually once, record the execution ARN and log stream; then corrupt a local source once to verify the failure path, alarm and email; record both runs in `docs/RESULTS.md`.

## B6 — CI/CD deploy workflow (PR `feature/deploy-workflow`)

### `.github/workflows/deploy.yml` (new)

```yaml
name: cloud-platform-deploy
on:
  push:
    tags: ["v*"]

permissions:
  id-token: write        # OIDC only - no stored AWS keys
  contents: read

jobs:
  plan:
    runs-on: ubuntu-latest
    environment: aws-plan
    defaults:
      run:
        working-directory: infra/terraform
    steps:
      - uses: actions/checkout@v4
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.9.x"
      - run: terraform fmt -check && terraform validate
      - run: terraform init
      - run: terraform plan -out=tfplan
      - uses: actions/upload-artifact@v4
        with:
          name: tfplan
          path: infra/terraform/tfplan

  apply:
    needs: plan
    runs-on: ubuntu-latest
    environment: aws-apply     # requires manual approval in GitHub
    defaults:
      run:
        working-directory: infra/terraform
    steps:
      - uses: actions/checkout@v4
      - uses: aws-actions/configure-aws-credentials@v4
        with:
          role-to-assume: ${{ vars.AWS_DEPLOY_ROLE_ARN }}
          aws-region: ${{ vars.AWS_REGION }}
      - uses: actions/download-artifact@v4
        with:
          name: tfplan
          path: infra/terraform
      - uses: hashicorp/setup-terraform@v3
        with:
          terraform_version: "1.9.x"
      - run: terraform init
      - run: terraform apply -auto-approve tfplan
```

The existing `ci.yml` continues to run pytest on every push; the deploy workflow only runs on version tags and requires a manual approval step (`aws-apply` environment) before any infrastructure change. The GitHub OIDC role must be created once in IAM with `trust` for `token.actions.githubusercontent.com` and a policy scoped to the project's resources — document the trust policy in `docs/RUNBOOK.md`.

## B7 — Power BI reconciliation (PR `feature/power-bi`)

### `analysis/reconciliation_powerbi.sql` (new — the SQL every DAX measure must match)

```sql
-- Control query: gold mart (Athena) - the numbers Power BI must reproduce.
SELECT programme_code, delivered_year, delivered_month,
       delivery_events, completed_events, delivered_quantity,
       total_delivery_value, completion_rate
FROM analytics.mart_programme_performance
ORDER BY programme_code, delivered_year, delivered_month;
```

DAX measures (Import mode over the gold table, never recomputed logic):

```dax
Delivery Events   = SUM ( mart_programme_performance[delivery_events] )
Completed Events  = SUM ( mart_programme_performance[completed_events] )
Delivered Qty     = SUM ( mart_programme_performance[delivered_quantity] )
Delivery Value    = SUM ( mart_programme_performance[total_delivery_value] )
Completion Rate   = DIVIDE ( [Completed Events], [Delivery Events] )
```

Connect via the Athena ODBC driver and the project workgroup, build one report page (completion rate by geography over months; delivery value by programme), apply the same filter as the control query, and paste the dashboard numbers next to the SQL output in `docs/RESULTS.md` — five measures, one evidence table.

## B8 — Release artifacts

1. `docs/RUNBOOK.md` (new): how to run manually (`aws states start-execution`), how to diagnose from a run ID (CloudWatch Insights query `fields @timestamp, message, accepted_rows, quarantined_rows | filter run_id = '<id>'`), how to re-run after failure (idempotent manifests make reruns safe), and the tested `terraform destroy` procedure.
2. `docs/RESULTS.md`: fill CI results, ingestion throughput (documented row count, wall time), Athena scanned-bytes comparison, ECS run duration, monthly cost from billing, dashboard reconciliation evidence.
3. Tag `v0.2.0` when the AWS-hosted pipeline is verified; tag `v1.0.0` after the monitored, scheduled, demonstrated platform passes all M-gates and the Gate C self-assessment.
