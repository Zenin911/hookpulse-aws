# HookPulse — Serverless Webhook Ingestion & Guaranteed-Delivery Engine

HookPulse is an AWS SAM serverless webhook ingestion and delivery service built to demonstrate an end-to-end **AWS Well-Architected Review** workflow using the **AWS Agent Toolkit** (`aws-well-architected-review` skill).

## Before vs. After Architecture

- **v1 (`v1-prototype` tag):** Monolithic synchronous Lambda (`WebhookFunction`) with wildcard IAM `*` permissions, no HMAC verification, no idempotency, no SQS/DLQ decoupling, and no CloudWatch Alarms.
- **v2 (`v2-well-architected` tag):** Hardened per `aws-well-architected-review-report.md`:
  - **Reliability (`REL04-BP02`, `REL04-BP04`, `REL05-BP02`, `REL05-BP04`, `REL09-BP01`):** API Gateway rate/burst throttling, atomic DynamoDB idempotency (`attribute_not_exists`), async **Amazon SQS + DLQ** (`maxReceiveCount: 4`) with `ReportBatchItemFailures`, and DynamoDB PITR + TTL.
  - **Security (`SEC02-BP01`, `SEC03-BP01`, `SEC08-BP02`, `SEC09-BP01`):** `HMAC-SHA256` signature verification backed by **SSM Parameter Store (`SecureString`)**, strict least-privilege ARN-scoped IAM policies, and DynamoDB SSE.
  - **Operational Excellence (`OPS08-BP01`, `OPS08-BP02`, `OPS04-BP02`):** Structured JSON logging with correlation IDs, X-Ray active tracing, **CloudWatch DLQ & Lambda Error Alarms**, and preventive **`cfn-guard` Well-Architected Guardrails** in CI.

## Quick Commands

```bash
# 1. Run unit tests
pytest -v

# 2. Validate template & Well-Architected Guardrails
cfn-lint template.yaml
sam validate
cfn-guard validate --rules guardrails/well-architected.guard --data template.yaml

# 3. Create SSM SecureString signing secret (one-time)
aws ssm put-parameter --name /hookpulse/webhook-secret --type SecureString --value "<your-secret>" --region ap-southeast-2 --profile hackathon

# 4. Build & Deploy to AWS
sam build
sam deploy --stack-name hookpulse-aws --resolve-s3 --capabilities CAPABILITY_IAM --region ap-southeast-2 --profile hackathon

# 5. Run Chaos Benchmark
python scripts/benchmark_chaos.py --api-url <API_URL> --secret <your-secret> --wait-secs 24 --label v2
```
