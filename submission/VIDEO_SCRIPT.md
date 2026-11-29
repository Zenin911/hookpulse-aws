# ≤ 3-Minute Demo Video Script & Recording Guide

**Target Length:** ~2 minutes 40 seconds (strictly under 3:00!)
**Recorder:** Windows Snipping Tool (`Win + Shift + R`), OBS Studio, or Clipchamp (1080p, clear mic audio, terminal font size ≥ 14pt).

---

## Pre-Recording Setup (2 minutes before hitting Record)
Open these 4 clean windows/tabs:
1. **Browser Tab 1 — Live HookPulse Webpage:** `https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com`
2. **Browser Tab 2 — AWS Console (`ap-southeast-2`):** CloudWatch → Alarms (`wa-hookpulse-dlq-depth-alarm` and `wa-hookpulse-ingest-errors-alarm`, both `OK`).
3. **Browser Tab 3 — GitHub Repo:** `https://github.com/Zenin911/hookpulse-aws` (showing the green CI badge & Mermaid diagram in `README.md`).
4. **Antigravity + PowerShell Terminal:** Open `D:\project\aws project\hookpulse-aws` with `aws-well-architected-review-report.md` and `guardrails/well-architected.guard` open, and run these prep lines in PowerShell:
   ```powershell
   cd "D:\project\aws project\hookpulse-aws"
   $env:Path = "$env:USERPROFILE\.local\bin;$env:LOCALAPPDATA\Programs\Amazon\AWSCLIV2;$env:Path"
   $v1Yaml = (git show v1-prototype:template.yaml) -join "`n"
   [System.IO.File]::WriteAllText("$env:TEMP\v1_template.yaml", $v1Yaml)
   cls
   ```

---

## Shot-by-Shot Script

### 0:00 – 0:25 | Act 1: Broken `v1` Baseline (Live Webpage + Terminal)
- **On Screen:** Start on the **Live Webpage** (`https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com`), click the **`v1 Baseline`** tab so judges immediately see red `FAILED` events (`50%` delivered), then show `benchmark_v1.json` / `README.md` Mermaid diagram.
- **Voiceover:**
  > "Hi! I'm submitting **HookPulse**, a serverless AWS webhook ingestion and delivery service. I built `v1` like a typical Day-1 prototype: one Lambda taking HTTP requests and synchronously forwarding webhooks. On the surface unit tests passed—but under a live chaos test with 40% downstream failures and slow spikes, **50% of webhooks failed**, **5 out of 5 retries caused duplicates**, p95 latency hit **6 seconds**, and unsigned spoof requests went right through."

### 0:25 – 1:10 | Act 2: Running the Agent Toolkit Well-Architected Review Skill
- **On Screen:** Switch to **Antigravity** showing `.agents/skills/aws-well-architected-review/SKILL.md` and scroll through `aws-well-architected-review-report.md` (Pillar Scorecard, Findings `FND-01`–`FND-05`, Eisenhower Matrix).
- **Voiceover:**
  > "Instead of guessing what to fix, I prompted Antigravity to run the **Well-Architected Review skill from the AWS Agent Toolkit**. It audited my SAM `template.yaml` and Lambda code, mapped findings to canonical Best Practice IDs like `REL04-BP02`, `REL04-BP04`, `SEC03-BP01`, and `OPS08-BP01`, and ranked them in an Eisenhower Matrix—catching synchronous coupling, wildcard IAM `dynamodb:*` on `*`, missing idempotency, and zero alarms."

### 1:10 – 1:50 | Act 3: The Fixes + Preventive `cfn-guard` Guardrails (`v2`)
- **On Screen:** Show `guardrails/well-architected.guard`, then switch to PowerShell and run:
  ```powershell
  cfn-guard validate --rules guardrails/well-architected.guard --data $env:TEMP\v1_template.yaml --show-summary fail
  cfn-guard validate --rules guardrails/well-architected.guard --data template.yaml
  ```
- **Voiceover:**
  > "I implemented the top fixes: decoupled ingestion and delivery using **Amazon SQS + a Dead-Letter Queue**, added SQS `MaximumConcurrency: 2` bulkhead isolation after catching our Free Plan's 10-concurrency limit in live logs, enforced **DynamoDB conditional idempotency**, locked down **least-privilege IAM** + **HMAC-SHA256** in **SSM Parameter Store**, and added **CloudWatch Alarms**. Best of all, I encoded every finding into **`cfn-guard` Well-Architected Guardrails** enforced in GitHub Actions CI—watch them fail 6 rules on `v1` and pass 100% on `v2`."

### 1:50 – 2:40 | Act 4: Live Webpage Proof + Before-vs-After Comparison
- **On Screen:**
  1. Switch back to the **Live Webpage** (`https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com`), click **`v2 Hardened`**, click **`Refresh Live Events`** (showing `100%` green `DELIVERED` events + `Duplicates Blocked`), and click **`Test Unsigned Spoof (Expect 401)`** (shows `Blocked by HMAC check -> HTTP 401`).
  2. Briefly flash **CloudWatch Alarms** (`wa-hookpulse-dlq-depth-alarm` & `wa-hookpulse-ingest-errors-alarm` both `OK`) and **GitHub Repo** (green CI badge).
  3. End in PowerShell running:
     ```powershell
     python scripts/compare_benchmarks.py
     ```
- **Voiceover:**
  > "Here on our live `v2` observability dashboard in `ap-southeast-2`, you can see the difference live: **100% of events delivered**, duplicates blocked automatically, and clicking **Test Unsigned Spoof** is immediately rejected with **HTTP 401**. Both CloudWatch Alarms are healthy, GitHub Actions CI is green, and comparing our live chaos benchmarks side-by-side: delivery jumped from **50% to 100%**, dropped events went from **10 to 0**, duplicates from **5/5 to 0/5**, API 5xx errors from **15 to 0**, and p50 latency dropped **7x**. Thanks for watching!"
