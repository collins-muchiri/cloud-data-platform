# Cloud data engineering: prove the ingestion contract before cloud deployment

**Research case study | 1 January 2027 | Muchiri Collins Kamama**

**Evidence status:** Architecture scaffold with executed local ingestion reference; AWS resources not deployed. Independent portfolio work; no institutional endorsement or measured client benefit is implied.

## Research question

Can a repeatable ingestion contract preserve a source checksum, reject invalid or duplicate records and keep aggregate totals unchanged when the same batch is replayed?

## Problem and significance

Disconnected programme spreadsheets make reliable measures difficult to reproduce. Scheduled ingestion may also double-count a previously processed file or silently accept invalid rows.

## Methodology and comparison

Feed a four-row fictional CSV through an in-memory reference loader. Hash source bytes with SHA-256, accept unique nonnegative service counts, quarantine duplicate IDs and negative values, and replay the same input. Compare accepted and quarantined counts and reconciled total. No AWS services or paid tools are used.

## Architecture and design decisions

Proposed platform: Python ingestion -> S3 bronze and quarantine -> Glue/Athena -> dbt silver/gold -> Power BI; EventBridge/Step Functions orchestration, CloudWatch and IAM controls. Current repository explicitly identifies itself as Week 1 scaffolding. Reference: digest -> manifest check -> validation -> accepted records/quarantine -> aggregate.

## Reproducible experiment

Clone this repository, check out the commit containing this case study, use a clean Python 3.10+ environment, and run from the repository root. Python 3.11/3.12 or later compatible dependencies are recommended; the local SDG run used pandas 2.2.3 and the DQ run used openpyxl 3.1.5. All data used here are fictional. 

```bash
python docs/evidence_experiment.py
```

See [experiment source](evidence_experiment.py). Capture the output, dependency versions and commit SHA. Compare the JSON values with the baseline below; differences require investigation, not silent updating.

## Results and interpretation

4 input rows; 2 accepted, 2 quarantined, 20 total services. Replaying the same bytes returned already_processed, and the manifest count remained 1. This demonstrates the local data contract only, not cloud orchestration, operational costs or durability.

Observed output, executed locally on 1 January 2027:

```json
{
  "accepted": 2,
  "manifest_count": 1,
  "quarantined": 2,
  "raw_rows": 4,
  "rerun": "already_processed",
  "service_total": 20
}
```

## Limitations and ethical boundaries

The local dictionary and set are process-local and not durable; no crash recovery, concurrent requests, schema drift, S3 permissions, dbt tests or Power BI reconciliation have been verified. The design specifies cloud components, but the platform is not a deployed system.

## Improvement tracking

Define durable manifest state and atomic commit semantics, persist local raw/quarantine/curated outputs and run a crash/retry test; implement dbt tests and reconcile SQL measures locally. Any future cloud deployment needs explicit budget approval and teardown validation.

| ID | Indicator | Baseline (2027-01-01) | Proposed acceptance target | Next action |
|---|---|---|---|---|
| CLOUD-01 | Duplicate batch accepted | 0 in same-process replay | 0 after process restart and retry | Persist manifest |
| CLOUD-02 | Rows reconciled | 4 = 2 accepted + 2 quarantined | 100% across fixture and restart cases | Capture record-level reason codes |
| CLOUD-03 | Cloud spend and freshness | Not measured | Budget and SLA agreed before deployment | Add cost and run monitoring |

Maintain an evidence register for each change: issue ID, hypothesis, input fixture/version, commit SHA, baseline, proposed target, observed retest, delta, pass/fail, reviewer, evidence link, date and next decision. For missing baselines record “not measured,” never zero. Keep the baseline fixed until the change is assessed. Review each release and after an approved pilot; do not present targets as achieved outcomes.

## References and traceability

- [Architecture and milestones](../README.md)
- [AWS Data Analytics Lens](https://docs.aws.amazon.com/wellarchitected/latest/analytics-lens/analytics-lens.html)
- [Repository README](../README.md)

The experiment is deliberately small and free to run. A reproducible synthetic result demonstrates a specific technical property, not an independently audited operational outcome.
