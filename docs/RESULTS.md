# Results log

Do not publish invented performance values. Record machine, Python version, row count and actual run command.

| Measurement | Status | Method |
|---|---|---|
| Unit tests | See GitHub Actions | pytest -q |
| Ingestion throughput | Not measured | Run a generated file of documented size and measure wall time |
| Idempotency | Covered by automated test | Run identical input twice and inspect manifest |
| Quarantine rate | Covered by invalid-row test | Rejected rows / source rows |
| AWS upload latency/cost | Not measured; AWS account required | CloudWatch and billing records |
| Athena scan bytes | Not measured; AWS account required | Athena query execution details |
