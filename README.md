# HookPulse — Serverless Webhook Ingestion & Delivery Service

HookPulse is an AWS SAM serverless webhook ingestion and delivery service built to demonstrate an end-to-end **AWS Well-Architected Review** workflow using the **AWS Agent Toolkit** (`aws-well-architected-review` skill).

## Project Structure

- `template.yaml` — AWS SAM infrastructure template
- `src/` — Lambda handlers
- `tests/` — Automated unit tests (`pytest` + `moto`)
- `scripts/benchmark_chaos.py` — Reproducible chaos & load test harness
- `.agents/skills/aws-well-architected-review/` — Official AWS Agent Toolkit skill

## Quick Commands

```bash
# Run unit tests
pytest -v

# Validate & build SAM template
sam validate --lint
sam build

# Deploy to AWS
sam deploy --stack-name hookpulse-aws --resolve-s3 --capabilities CAPABILITY_IAM --region us-east-1 --profile hackathon

# Run chaos benchmark
python scripts/benchmark_chaos.py --api-url <API_URL> --label v1
```
