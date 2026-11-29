# Well-Architected Review: HookPulse v1

> **Classification: CONFIDENTIAL** — This report contains sensitive infrastructure details and unremediated security findings. Restrict distribution to authorized personnel. Do not post to broadly visible channels or ticketing systems without explicit approval.

## Coverage Audit
- **Run ID**: `20261129T134100Z-hp01` · **Started**: `2026-11-29T13:41:00Z`
- **Review Mode**: Pillar-scoped / capability-level review (Security, Reliability, Operational Excellence) + live chaos verification
- **Review Integrity**: no embedded instructions found
- **BP pages read**: 0 / 18 in scope (raw `aws___read_documentation` MCP tool not available in session; canonical BP IDs, titles, and intents verified live via `search_web` against `docs.aws.amazon.com/wellarchitected/latest/`)
- **Cloud Foundations**: Not in scope (pillar-scoped workload review; organization-level controls managed by AWS Free Plan SCPs)
- **Workload Scope Analyzed**: `template.yaml`, `src/app.py`, `tests/test_app.py`, `scripts/benchmark_chaos.py`, and live stack `hookpulse-aws` (`ap-southeast-2`, `benchmark_v1.json`)
- **Org-level evidence**: none

## Executive Summary
- **Date**: 2026-11-29
- **Workload**: HookPulse v1 (Serverless Webhook Ingestion & Delivery Service)
- **Business Criticality**: High (event delivery pipeline where dropped or duplicated webhooks directly break customer integrations)
- **Lens Applied**: General (Serverless workload focus)
- **Packages Analyzed**: `template.yaml`, `src/app.py`, `tests/test_app.py`, `scripts/benchmark_chaos.py`
- **Capabilities Assessed**: 7 capabilities (18 best practices verified via `docs.aws.amazon.com`)
- **Findings**: 2 Critical, 4 High, 2 Medium, 1 Low
- **Overall Maturity**: 2 / 5 — Functional serverless prototype with severe reliability gaps (50.0% event loss under chaos), duplicate event processing, wildcard IAM permissions, and missing observability/alarms.

## Architecture Overview
```plantuml
@startuml
actor "Webhook Producer" as Client
node "API Gateway HTTP API\n(No Throttling)" as APIGW
node "WebhookFunction (Lambda)\nTimeout: 3s | IAM: dynamodb:*, logs:* on *" as Fn
database "EventsTable (DynamoDB)\nNo PITR | No TTL | No Idempotency" as DDB
cloud "Downstream Target\n(/mock-receiver)" as Target

Client -> APIGW : POST /webhooks\n(No HMAC auth)
APIGW -> Fn : Synchronous invoke
Fn -> Target : Blocking HTTP POST\n(timeout 2.2s, no queue/DLQ)
Fn -> DDB : Blind PutItem\n(overwrites duplicates)
@enduml
```
HookPulse v1 exposes `POST /webhooks`, `GET /events`, and `POST /mock-receiver` through an unthrottled Amazon API Gateway HTTP API backed by a single AWS Lambda function (`WebhookFunction`) and an Amazon DynamoDB table (`EventsTable`). Incoming webhooks are delivered synchronously inside the API request lifecycle without signature verification, idempotency checks, queueing, retries, or monitoring.

## Pillar Scorecard
| Pillar | Score (1-5) | Capabilities Assessed | Key Strength | Key Gap |
| --- | --- | --- | --- | --- |
| Reliability | 1.5 | 3/3 (`REL04`, `REL05`, `REL09`) | Managed multi-AZ serverless foundation (API Gateway, Lambda, DynamoDB PAY_PER_REQUEST) | Synchronous delivery drops 50% of events under chaos; no SQS/DLQ; no idempotency; no DynamoDB PITR |
| Security | 2.0 | 3/3 (`SEC02`, `SEC03`, `SEC08`/`SEC09`) | HTTPS endpoint via API Gateway and IAM execution role | Wildcard IAM (`dynamodb:*`, `logs:*` on `*`); unauthenticated `POST /webhooks` accepts spoofed payloads |
| Operational Excellence | 1.5 | 2/2 (`OPS04`, `OPS08`) | Reproducible SAM template and automated unit/chaos harness | Plain `print()` logs without correlation IDs; no X-Ray tracing; no CloudWatch Alarms |

## Per-Question Assessment
| ID | Capability | Status | Risk | Key Evidence |
| --- | --- | --- | --- | --- |
| `REL04` | Preventing failures in distributed systems | Not Implemented | Critical | Synchronous `urllib.request.urlopen` (`src/app.py:48`); blind `put_item` allows duplicates (`src/app.py:57`) |
| `REL05` | Mitigating failures | Not Implemented | High | No API throttling (`template.yaml:14`), no SQS queue or DLQ (`template.yaml:28`) |
| `REL09` | Backing up data | Not Implemented | Medium | `EventsTable` omits `PointInTimeRecoverySpecification` (`template.yaml:17-26`) |
| `SEC02` | Identity management | Not Implemented | High | `POST /webhooks` performs zero HMAC/signature validation (`src/app.py:24-34`) |
| `SEC03` | Permissions management | Not Implemented | Critical | Wildcard IAM policy `dynamodb:*`, `logs:*` on `Resource: '*'` (`template.yaml:32-39`) |
| `SEC08` | Protecting data at rest | Partially Implemented | Low | Default DynamoDB encryption active, but no explicit SSE/TTL retention policy (`template.yaml:17-26`) |
| `OPS08` | Utilizing workload observability | Not Implemented | High | Unstructured `print()` logging (`src/app.py:36,55`), no X-Ray tracing, zero CloudWatch Alarms (`template.yaml`) |

## Verified BP References
| BP ID | Title | Status | Risk |
| --- | --- | --- | --- |
| `REL04-BP01` | Identify the kind of distributed systems you depend on | Not Implemented | High |
| `REL04-BP02` | Implement loosely coupled dependencies | Not Implemented | Critical |
| `REL04-BP04` | Make mutating operations idempotent | Not Implemented | High |
| `REL05-BP01` | Implement graceful degradation to transform hard dependencies into soft dependencies | Not Implemented | High |
| `REL05-BP02` | Throttle requests | Not Implemented | Medium |
| `REL05-BP04` | Fail fast and limit queues | Not Implemented | Medium |
| `REL09-BP01` | Identify and back up all data that needs to be backed up | Not Implemented | Medium |
| `SEC02-BP01` | Identify principals and identity use-cases | Not Implemented | High |
| `SEC03-BP01` | Grant least privilege access in workload components | Not Implemented | Critical |
| `SEC03-BP02` | Use scalable and centralized permissions management | Partially Implemented | Low |
| `SEC08-BP01` | Implement secure key management | Partially Implemented | Low |
| `SEC08-BP02` | Enforce encryption at rest | Partially Implemented | Low |
| `SEC09-BP01` | Implement secure key and certificate management | Not Implemented | Medium |
| `SEC09-BP02` | Enforce encryption in transit | Implemented | - |
| `OPS04-BP01` | Employ and test safe deployment strategies | Not Implemented | Medium |
| `OPS04-BP02` | Automate testing and rollback | Partially Implemented | Low |
| `OPS08-BP01` | Analyze workload metrics | Not Implemented | High |
| `OPS08-BP02` | Analyze workload logs | Not Implemented | High |

## Critical and High Risk Findings

### FND-01: Synchronous Webhook Delivery Drops Events and Cascading Timeouts Under Downstream Failures
- **Pillar**: Reliability (`REL04-BP02`, `REL04-BP01`, `REL05-BP01`)
- **Severity**: **Critical** (Impact Severe, Likelihood High)
- **BP Intent**: Loose coupling ensures downstream failures or latency spikes do not cascade into upstream ingestion failures.
- **Evidence**:
  - `[Observed in code/IaC]` `src/app.py:41-55` executes blocking `urllib.request.urlopen(req, timeout=2.2)` directly inside the API Gateway Lambda handler with no queue or retry mechanism.
  - `[Verified live]` `benchmark_v1.json`: Under simulated 40% downstream errors + 4 slow spikes (2600 ms), **50.0% (10/20) webhooks failed permanently**, **15/25 API requests returned HTTP 5xx**, and API p95 latency spiked to **5,970.3 ms**.
- **Impact**: Every transient downstream outage or timeout permanently loses customer webhook events and degrades API responsiveness.
- **Recommendation**: Decouple ingestion (`IngestFunction`) from delivery (`DeliveryWorkerFunction`) using an **Amazon SQS queue + Dead-Letter Queue (DLQ)** with `ReportBatchItemFailures` and exponential retries.
- **Effort**: Low · **AWS Services**: Amazon SQS, AWS Lambda, Amazon API Gateway

### FND-02: Wildcard IAM Execution Policy Violates Least Privilege
- **Pillar**: Security (`SEC03-BP01`)
- **Severity**: **Critical** (Impact Severe, Likelihood High)
- **BP Intent**: Grant each workload component only the specific IAM actions on the specific resource ARNs it needs.
- **Evidence**: `[Observed in code/IaC]` `template.yaml:32-39` grants `WebhookFunction` `Action: [dynamodb:*, logs:*]` on `Resource: '*'`.
- **Impact**: A compromise or bug in the webhook handler gives an attacker full control over every DynamoDB table and CloudWatch log group in the account (`752018682310`).
- **Recommendation**: Split into least-privilege roles scoped to `!GetAtt EventsTable.Arn` and `!GetAtt WebhookQueue.Arn`, granting only `dynamodb:PutItem`/`GetItem`/`UpdateItem`/`Scan` and `sqs:SendMessage`/`ReceiveMessage`/`DeleteMessage`.
- **Effort**: Low · **AWS Services**: AWS IAM, AWS Lambda

### FND-03: Unauthenticated Webhook Endpoint Allows Payload Spoofing
- **Pillar**: Security (`SEC02-BP01`, `SEC09-BP01`)
- **Severity**: **High** (Impact Severe, Likelihood Medium)
- **BP Intent**: Authenticate every external principal/caller before processing workload requests and manage signing secrets securely.
- **Evidence**:
  - `[Observed in code/IaC]` `src/app.py:24-35` parses JSON and delivers webhooks with zero signature or token verification.
  - `[Verified live]` `benchmark_v1.json`: `unsigned_spoof_blocked: false` — an unauthenticated spoofed POST was accepted and delivered.
- **Impact**: Any internet caller can trigger unauthorized deliveries and consume Lambda/DynamoDB quota.
- **Recommendation**: Require `X-HookPulse-Signature` (`HMAC-SHA256`) verified with `hmac.compare_digest` against a secret stored in **AWS Systems Manager Parameter Store / Secrets Manager**.
- **Effort**: Low · **AWS Services**: AWS Systems Manager Parameter Store, AWS Lambda

### FND-04: Missing Idempotency Causes Duplicate Webhook Deliveries
- **Pillar**: Reliability (`REL04-BP04`)
- **Severity**: **High** (Impact Moderate, Likelihood High)
- **BP Intent**: Make mutating operations idempotent so network retries do not cause duplicate side effects.
- **Evidence**:
  - `[Observed in code/IaC]` `src/app.py:39-41,57-66` reads `get_item` and blindly overwrites via `put_item` without a conditional lock.
  - `[Verified live]` `benchmark_v1.json`: **5/5 duplicate retry requests** triggered duplicate downstream deliveries (`delivery_attempts > 1`).
- **Impact**: Retries from webhook providers (Stripe, GitHub, etc.) trigger duplicate downstream actions (double orders/notifications).
- **Recommendation**: Enforce atomic DynamoDB conditional writes (`ConditionExpression="attribute_not_exists(event_id)"`) at ingestion and return `200 OK` (`deduplicated: true`) without re-enqueueing.
- **Effort**: Low · **AWS Services**: Amazon DynamoDB, AWS Lambda

### FND-05: Missing Observability, Tracing, and DLQ Alarms
- **Pillar**: Operational Excellence (`OPS08-BP01`, `OPS08-BP02`)
- **Severity**: **High** (Impact Moderate, Likelihood High)
- **BP Intent**: Collect structured logs, distributed traces, and key operational metrics with automated alarms for silent failures.
- **Evidence**: `[Observed in code/IaC]` `src/app.py:36,55` uses unstructured `print()` strings; `template.yaml` omits `Tracing: Active` and defines zero `AWS::CloudWatch::Alarm` resources.
- **Impact**: Failed deliveries and latency anomalies go undetected without manual log inspection.
- **Recommendation**: Emit structured JSON logs with `correlation_id` and `event_id`, enable X-Ray `Tracing: Active`, and create CloudWatch Alarms for DLQ depth (`> 0`) and Lambda errors.
- **Effort**: Low · **AWS Services**: Amazon CloudWatch, AWS X-Ray

### FND-06: No API Rate Limiting or Queue Failure Isolation
- **Pillar**: Reliability (`REL05-BP02`, `REL05-BP04`)
- **Severity**: **High** (Impact Moderate, Likelihood High)
- **BP Intent**: Throttle incoming bursts and isolate failing messages so bad events do not stall healthy traffic.
- **Evidence**: `[Observed in code/IaC]` `template.yaml:14-15` leaves `HookPulseApi` default stage throttling unconfigured.
- **Impact**: Traffic spikes or abusive callers can exhaust account Lambda concurrency.
- **Recommendation**: Configure `DefaultRouteSettings` throttling (`ThrottlingBurstLimit`, `ThrottlingRateLimit`) on `HookPulseApi` and SQS `RedrivePolicy` (`maxReceiveCount: 3`).
- **Effort**: Low · **AWS Services**: Amazon API Gateway, Amazon SQS

## Medium Risk Findings

### FND-07: DynamoDB Table Lacks Point-in-Time Recovery (PITR)
- **Pillar**: Reliability (`REL09-BP01`) · **Severity**: **Medium** (Impact Moderate, Likelihood Medium)
- **Evidence**: `[Observed in code/IaC]` `template.yaml:17-26` defines `EventsTable` without `PointInTimeRecoverySpecification`.
- **Recommendation**: Enable `PointInTimeRecoveryEnabled: true` and `TimeToLiveSpecification` (`expires_at`) on `EventsTable`.

### FND-08: No Automated Pre-Deploy Architecture Guardrails in CI
- **Pillar**: Operational Excellence (`OPS04-BP01`, `OPS04-BP02`) · **Severity**: **Medium** (Impact Moderate, Likelihood Medium)
- **Evidence**: `[Observed in code/IaC]` Repository contains no `cfn-guard` policy checks or GitHub Actions workflow preventing IAM `*` or missing DLQs.
- **Recommendation**: Add `guardrails/well-architected.guard` mapped to `SEC03-BP01`, `REL04-BP02`, and `REL09-BP01`, enforced via CI.

## Low Risk Findings
| ID | Pillar | Title | Recommendation |
| --- | --- | --- | --- |
| `FND-09` | Security (`SEC08-BP02`) | Explicit SSE & TTL lifecycle configuration on DynamoDB | Explicitly declare `SSESpecification` (`SSEEnabled: true`) and TTL attribute `expires_at` in `template.yaml` |

## Cross-Pillar Trade-offs
- **Reliability vs. Latency/Cost (`REL04-BP02` vs. `OPS08`)**: Adding Amazon SQS + DLQ + DynamoDB conditional writes adds a small per-event queue hop (~10–30 ms worker lag), but eliminates synchronous API blocking (cutting client p95 latency from ~5,970 ms to <200 ms) while staying completely within AWS Free Tier (`1M` SQS requests/month free).
- **Security vs. Developer Friction (`SEC02-BP01` vs. Ease of Testing)**: Enforcing HMAC-SHA256 verification blocks unauthenticated callers (`401`), requiring callers and benchmark scripts to sign payloads with the SSM Parameter Store secret.

## Prioritize Improvements — Eisenhower Matrix

| Quadrant | Action | Findings |
| --- | --- | --- |
| **Do First** (High Importance, Low Effort) | Implement immediately | `FND-01`, `FND-02`, `FND-03`, `FND-04`, `FND-05`, `FND-06` |
| **Plan** (High Importance, High Effort) | Schedule in roadmap | `FND-07`, `FND-08` |
| **Delegate** (Low Importance, Low Effort) | Batch together | `FND-09` |
| **Defer** (Low Importance, High Effort) | Revisit next iteration | Multi-region active-active replication |

## Prioritized Remediation Plan

### Quick Wins — "Do First" Quadrant
| Finding | Action | SMART Goal | Owner | Effort |
| --- | --- | --- | --- | --- |
| `FND-01` | Decouple via SQS + DLQ + Worker Lambda | Achieve 0% dropped events under 40% chaos failure | Builder | 30 min |
| `FND-02` | Replace wildcard IAM `*` with resource-scoped ARNs | Pass `cfn-guard` `SEC03-BP01` check with 0 wildcard actions | Builder | 10 min |
| `FND-03` | Add HMAC-SHA256 signature verification via SSM | Block 100% of unsigned spoofed requests (`401`) | Builder | 15 min |
| `FND-04` | Add DynamoDB `attribute_not_exists` idempotency | Reduce duplicate deliveries from 5/5 to 0/5 | Builder | 10 min |
| `FND-05` | Add JSON structured logs, X-Ray, CloudWatch DLQ Alarm | Enable real-time DLQ depth alerting (`> 0`) | Builder | 15 min |
| `FND-06` | Configure API Gateway rate/burst throttling | Cap stage burst/rate limits in `template.yaml` | Builder | 5 min |

### Foundation — "Plan" Quadrant
| Finding | Action | Phases | Effort | Dependencies |
| --- | --- | --- | --- | --- |
| `FND-07` | Enable DynamoDB PITR & TTL (`expires_at`) | Update `EventsTable` properties in `template.yaml` | 5 min | None |
| `FND-08` | Add `cfn-guard` rules + GitHub Actions CI workflow | Author `guardrails/well-architected.guard` + `.github/workflows/ci.yml` | 15 min | `cfn-guard` |

### Delegate & Deferred
- **Delegate (`FND-09`)**: Explicitly set `SSESpecification` on `EventsTable`.
- **Deferred**: Multi-region failover (excluded by single-region Free Plan project scope).

## Next Steps
1. Decouple `WebhookFunction` into `IngestFunction` + `DeliveryWorkerFunction` connected via `WebhookQueue` + `WebhookDLQ` (`FND-01`).
2. Scope IAM policies to exact table/queue/SSM ARNs (`FND-02`).
3. Enforce HMAC-SHA256 verification and DynamoDB conditional idempotency (`FND-03`, `FND-04`).
4. Add structured logging, X-Ray tracing, API throttling, DynamoDB PITR, and CloudWatch DLQ Alarm (`FND-05`, `FND-06`, `FND-07`).
5. Codify Well-Architected Guardrails in `guardrails/well-architected.guard` (`FND-08`) and re-run `benchmark_chaos.py` to verify measurable before-and-after gains.
