# ≤ 3-Minute Demo Video Script & Recording Guide

**Target Length:** ~2 minutes 45 seconds (strictly under 3:00!)
**Recorder:** Windows Snipping Tool (`Win + Shift + R`), OBS Studio, or Clipchamp (1080p, clear mic audio, terminal font size ≥ 14pt).

---

## Pre-Recording Setup (2 minutes before hitting Record)
Open these 4 tabs/windows ready to switch cleanly:
1. **VS Code / Antigravity** open to `D:\project\aws project\hookpulse-aws` with `aws-well-architected-review-report.md` and `template.yaml` open.
2. **PowerShell Terminal** inside `D:\project\aws project\hookpulse-aws` with clean screen (`cls`).
3. **Browser Tab 1:** AWS Console → CloudWatch → Alarms (`ap-southeast-2`) showing `wa-hookpulse-dlq-depth-alarm` and `wa-hookpulse-ingest-errors-alarm`.
4. **Browser Tab 2:** GitHub repo (`https://github.com/Zenin911/hookpulse-aws`) showing the passing CI / clean commit history.

---

## Shot-by-Shot Script

### 0:00 – 0:25 | Act 1: The Problem & Broken v1 Baseline
- **On Screen:** Show `v1` architecture in `README.md` / `aws-well-architected-review-report.md` and run or show `benchmark_v1.json` in terminal.
- **Voiceover:**
  > "Hi! I'm submitting **HookPulse**, a serverless AWS webhook ingestion and delivery service. I built v1 like a typical Day-1 prototype: one Lambda taking HTTP requests and synchronously forwarding webhooks. Looks fine in unit tests—but when I ran a live chaos test with 40% downstream failures and slow spikes, **50% of webhooks were dropped**, **5 out of 5 retries caused duplicates**, p95 latency hit **6 seconds**, and unsigned spoof requests went right through."

### 0:25 – 1:10 | Act 2: Running the Agent Toolkit Well-Architected Review Skill
- **On Screen:** Show Antigravity with `.agents/skills/aws-well-architected-review/SKILL.md` and scroll through `aws-well-architected-review-report.md` (Pillar Scorecard, Findings `FND-01`–`FND-04`, Eisenhower Matrix).
- **Voiceover:**
  > "Instead of guessing what to fix, I prompted Antigravity to run the **Well-Architected Review skill from the AWS Agent Toolkit**. It audited my `template.yaml` and Python handlers, mapped findings to canonical Best Practice IDs like `REL04-BP02`, `REL04-BP04`, `SEC03-BP01`, and `OPS08-BP01`, and prioritized them in an Eisenhower Matrix. Look at the Critical catches: synchronous coupling losing events, wildcard IAM `dynamodb:*` on `*`, no idempotency, and zero alarms."

### 1:10 – 1:55 | Act 3: The Fixes + Well-Architected Guardrails (`v2`)
- **On Screen:** Show `git diff v1-prototype v2-well-architected -- template.yaml` or `template.yaml` + `guardrails/well-architected.guard`. Run in terminal:
  ```powershell
  cfn-guard validate --rules guardrails/well-architected.guard --data $env:TEMP\v1_template.yaml --show-summary fail
  cfn-guard validate --rules guardrails/well-architected.guard --data template.yaml
  ```
- **Voiceover:**
  > "I implemented the top fixes: decoupled ingestion and delivery using **Amazon SQS + a Dead-Letter Queue**, added SQS `MaximumConcurrency: 2` bulkhead isolation so background retries can't starve ingestion, enforced **DynamoDB conditional idempotency**, locked down **least-privilege IAM** + **HMAC-SHA256** secrets in **SSM Parameter Store**, and added **CloudWatch Alarms**. Best of all, I encoded those findings into **`cfn-guard` Well-Architected Guardrails** in CI—watch them fail on `v1` and pass 100% on `v2`."

### 1:55 – 2:45 | Act 4: Live Before-vs-After Proof on AWS
- **On Screen:** Run the live v2 benchmark command in terminal (or show `benchmark_v1.json` vs `benchmark_v2.json` side-by-side) and briefly flash CloudWatch Alarms (`OK`) + X-Ray/Logs.
  ```powershell
  $sec = aws ssm get-parameter --name /hookpulse/webhook-secret --with-decryption --query "Parameter.Value" --output text --region ap-southeast-2 --profile hackathon
  python scripts/benchmark_chaos.py --api-url https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com --label v2 --count 20 --duplicates 5 --fail-rate 0.4 --delay-ms 1200 --secret $sec --workers 3 --wait-secs 35
  python scripts/compare_benchmarks.py
  ```
- **Voiceover:**
  > "Running the exact same chaos test live against AWS `ap-southeast-2`: delivery success jumped from **50% to 100% (20/20)**, dropped events went from **10 to 0**, duplicates dropped from **5/5 to 0/5**, API 5xx errors fell from **15 to 0**, p50 latency dropped **7x** to ~450 ms, and unsigned spoofs are blocked with 401. Everything is live on GitHub with CI enforcing our Well-Architected Guardrails. Thanks for watching!"
