# HookPulse — Serverless Webhook Ingestion & Guaranteed-Delivery Engine

[![HookPulse Well-Architected CI](https://github.com/Zenin911/hookpulse-aws/actions/workflows/ci.yml/badge.svg)](https://github.com/Zenin911/hookpulse-aws/actions/workflows/ci.yml)

**HookPulse** is a serverless AWS webhook ingestion and delivery service built for the AWS Builder Center **"Let the Agent Review You"** hackathon, demonstrating an end-to-end **AWS Well-Architected Review** workflow using the **AWS Agent Toolkit** (`aws-well-architected-review` skill).

- **Live Observability Dashboard (`ap-southeast-2`):** https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com
- **Full Review Report:** [aws-well-architected-review-report.md](aws-well-architected-review-report.md)
- **Automated Guardrails:** [guardrails/well-architected.guard](guardrails/well-architected.guard)

---

## Architecture: Before (`v1-prototype`) vs. After (`v2-well-architected`)

```mermaid
flowchart LR
    subgraph V1["v1: Day-1 Prototype (50% event loss)"]
        C1["Webhook Client"] -->|"No Auth / No Throttling"| AP1["API Gateway"]
        AP1 --> L1["Monolith Lambda (Wildcard IAM *)"]
        L1 -->|"Blocking HTTP (Drops on 500/Timeout)"| T1["Flaky Downstream"]
        L1 -->|"No Idempotency"| D1["DynamoDB (Duplicates!)"]
    end

    subgraph V2["v2: Well-Architected Build (100% delivery)"]
        C2["Webhook Client"] -->|"HMAC-SHA256 + Rate Limit"| AP2["API Gateway"]
        AP2 --> L2A["Ingest Lambda (Least-Privilege IAM)"]
        L2A -->|"Conditional PutItem (Idempotency)"| D2["DynamoDB (PITR + SSE + TTL)"]
        L2A -->|"Async Decouple"| SQS["SQS Queue + DLQ"]
        SQS -->|"MaxConcurrency=2 Bulkhead"| L2B["Worker Lambda (Partial Batch Failures)"]
        L2B --> T2["Flaky Downstream (0% lost)"]
        SQS -->|"Depth > 0"| CW["CloudWatch Alarms + X-Ray"]
    end
```

---

## Live Before-vs-After Chaos Benchmark (`ap-southeast-2`)

Both `v1` and `v2` were tested against the live deployed AWS stack using `scripts/benchmark_chaos.py` (`20` unique webhooks, `5` duplicate retries, `40%` simulated downstream HTTP 500 failures, `4` slow `2,600 ms` spikes, and an unauthenticated spoof test):

| Metric | `v1` (Before Review) | `v2` (After Fixes) | Improvement |
| --- | --- | --- | --- |
| **Delivery Success Rate** | `50.0%` (10/20) | **`100.0%` (20/20)** | **+50.0 pts** |
| **Dropped / Failed Events** | `10` | **`0`** | **100% eliminated** |
| **Duplicate Deliveries** | `5/5` | **`0/5`** | **100% deduplicated** |
| **API 5xx Errors** | `15/25` | **`0/25`** | **100% eliminated** |
| **Ingest Latency (p50 / p95)** | `3,153.7 ms / 5,970.3 ms` | **`451.2 ms / 1,760.1 ms`** | **7.0x faster p50** |
| **Unsigned Spoof Blocked** | `False` | **`True` (HTTP 401)** | **Spoofing blocked** |
| **`cfn-guard` Guardrails** | `FAIL` (6 rules violated) | **`PASS` (0 violations)** | **CI-enforced** |

---

## Well-Architected Findings Implemented

| Best Practice ID | Pillar | Fix Implemented in `v2` |
| --- | --- | --- |
| `REL04-BP02` | Reliability | Decoupled ingestion (`IngestFunction`) from delivery (`DeliveryWorkerFunction`) via Amazon SQS |
| `REL04-BP04` | Reliability | Atomic DynamoDB conditional writes (`attribute_not_exists(event_id)`) for idempotency |
| `REL05-BP02` / `REL05-BP04` | Reliability | API Gateway stage throttling, SQS Dead-Letter Queue (`maxReceiveCount: 4`), and `MaximumConcurrency: 2` bulkhead isolation |
| `REL09-BP01` / `SEC08-BP02` | Reliability / Security | Enabled DynamoDB Point-in-Time Recovery (PITR), SSE encryption at rest, and 7-day TTL |
| `SEC02-BP01` / `SEC09-BP01` | Security | Required `X-HookPulse-Signature` (`HMAC-SHA256`) verified against SSM Parameter Store `SecureString` |
| `SEC03-BP01` | Security | Replaced wildcard `dynamodb:*` / `logs:*` on `*` with resource-ARN-scoped IAM policies |
| `OPS08-BP01` / `OPS08-BP02` | Operational Excellence | Structured JSON logging with correlation IDs, AWS X-Ray active tracing, and CloudWatch DLQ/Error Alarms |
| `OPS04-BP02` | Operational Excellence | Codified `guardrails/well-architected.guard` (`cfn-guard`) + GitHub Actions CI |

---

## Quick Verification Commands

```bash
# 1. Run unit tests (moto-mocked DynamoDB, SQS, SSM)
pytest -v

# 2. Validate template & Well-Architected Guardrails
cfn-lint template.yaml
sam validate --region ap-southeast-2
cfn-guard validate --rules guardrails/well-architected.guard --data template.yaml

# 3. Print Before-vs-After Benchmark Comparison
python scripts/compare_benchmarks.py

# 4. Deploy to AWS
aws ssm put-parameter --name /hookpulse/webhook-secret --type SecureString --value "<your-secret>" --region ap-southeast-2
sam build
sam deploy --stack-name hookpulse-aws --resolve-s3 --capabilities CAPABILITY_IAM --region ap-southeast-2
```
