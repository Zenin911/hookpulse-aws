# HookPulse — Let the Agent Review You Submission Write-Up

> Copy and paste the sections below into your AWS Builder Center hackathon submission form.

---

## Project Title
**HookPulse: Turning a Fragile Serverless Webhook Prototype into a Guardrail-Enforced AWS Architecture**

## Repository
`https://github.com/Zenin911/hookpulse-aws`

## What I Built
**HookPulse** is a serverless webhook ingestion and delivery service on AWS (`API Gateway HTTP API` + `AWS Lambda` + `Amazon SQS` + `Amazon DynamoDB` + `AWS SSM Parameter Store` + `Amazon CloudWatch`).

I intentionally built **v1** (`v1-prototype` git tag) the way many builders ship a Day-1 prototype: one monolithic Lambda handling `POST /webhooks`, writing to DynamoDB, and synchronously POSTing to downstream webhook receivers. On the surface, unit tests passed. Under a real chaos test against the live AWS endpoint (`ap-southeast-2`), **50% of webhooks were silently lost**, retries caused **5/5 duplicate deliveries**, p95 latency spiked to **5,970 ms**, and unauthenticated callers could spoof events.

## How I Used the Agent Toolkit Well-Architected Review Skill
I ran the official **`aws-well-architected-review` skill** from `aws/agent-toolkit-for-aws` inside **Antigravity**, explicitly prompting it to audit `HookPulse v1` across **Security**, **Reliability**, and **Operational Excellence**.

The skill produced [aws-well-architected-review-report.md](../aws-well-architected-review-report.md) with an Eisenhower matrix ranking 9 findings (2 Critical, 4 High, 2 Medium, 1 Low) mapped to canonical AWS Well-Architected Best Practices (`REL04-BP02`, `REL04-BP04`, `REL05-BP02`, `REL05-BP04`, `REL09-BP01`, `SEC02-BP01`, `SEC03-BP01`, `SEC08-BP02`, `OPS08-BP01`).

## Which Recommendations I Chose & Why
Instead of polishing minor items, I targeted the highest-leverage **Do First** architectural fixes plus **automated Well-Architected Guardrails**:

1. **Async Decoupling + DLQ + Bulkhead Isolation (`REL04-BP02`, `REL05-BP04`):** Split the monolith into `IngestFunction` + `DeliveryWorkerFunction` connected via `WebhookQueue` and `WebhookDLQ` (`maxReceiveCount: 4`, `ReportBatchItemFailures`). During live AWS load testing, CloudWatch logs also revealed our Free Plan account's `ConcurrentExecutions: 10` ceiling caused background workers to starve ingestion — which we solved cleanly with SQS `ScalingConfig: MaximumConcurrency: 2` bulkhead isolation.
2. **Atomic Idempotency (`REL04-BP04`):** Enforced DynamoDB conditional writes (`ConditionExpression="attribute_not_exists(event_id)"`) so provider retries return `200 DEDUPLICATED` without re-enqueueing duplicate deliveries.
3. **Least-Privilege IAM & HMAC Authentication (`SEC03-BP01`, `SEC02-BP01`, `SEC09-BP01`):** Replaced wildcard `dynamodb:*` / `logs:*` on `Resource: '*'` with resource-ARN-scoped policies, isolated `/mock-receiver` into its own zero-privilege function, and required `X-HookPulse-Signature` (`HMAC-SHA256`) backed by an encrypted **SSM `SecureString`** parameter.
4. **Observability + Preventive & Detective Guardrails (`OPS08-BP01`, `OPS04-BP02`):** Enabled X-Ray active tracing, structured JSON logging with correlation IDs, CloudWatch Alarms on DLQ depth and ingest errors, and codified **`guardrails/well-architected.guard`** (`cfn-guard`) + GitHub Actions CI so future commits cannot reintroduce any reviewed gap.

## Measurable Before-and-After Proof (Live AWS `ap-southeast-2`)
Both `v1` (`benchmark_v1.json`) and `v2` (`benchmark_v2.json`) were tested against the live deployed API with 20 unique events, 5 duplicate retries, 40% simulated downstream HTTP 500s, 4 slow 2,600 ms downstream spikes, and an unsigned spoof probe:

| Metric | HookPulse v1 (Before) | HookPulse v2 (After) | Improvement |
| --- | --- | --- | --- |
| **Delivery Success Rate** | `50.0%` (10/20) | **`100.0%` (20/20)** | **+50.0 pts** |
| **Dropped / Failed Events** | `10` | **`0`** | **100% eliminated** |
| **Duplicate Deliveries** | `5/5` | **`0/5`** | **100% deduplicated** |
| **API 5xx Errors** | `15/25` | **`0/25`** | **100% eliminated** |
| **Client Latency (p50 / p95)** | `3,153.7 ms / 5,970.3 ms` | **`451.2 ms / 1,760.1 ms`** | **7.0x faster p50** |
| **Unsigned Spoof Blocked** | `False` | **`True` (HTTP 401)** | **Spoofing blocked** |
| **`cfn-guard` Guardrails** | `FAIL` (6 rules violated) | **`PASS` (0 violations)** | **CI-enforced** |
