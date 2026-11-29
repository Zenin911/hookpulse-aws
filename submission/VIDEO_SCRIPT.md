# ≤ 3-Minute Demo Video Script & Recording Guide

**Target Length:** ~2 minutes 35 seconds (strictly under 3:00)
**Voiceover Rule:** Talk naturally like you're explaining your build to a friend—short sentences, zero tongue-twister AWS codes (the Best Practice IDs stay clearly visible on screen while you speak).

---

## Pre-Recording Prep (Run once before hitting Record)
Open these 4 tabs/windows:
1. **Browser Tab 1 — Live Webpage:** `https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com`
2. **Browser Tab 2 — AWS Console (`ap-southeast-2`):** CloudWatch → Alarms (`OK`)
3. **Browser Tab 3 — GitHub Repo:** `https://github.com/Zenin911/hookpulse-aws`
4. **Antigravity + PowerShell:** Open `D:\project\aws project\hookpulse-aws` with `aws-well-architected-review-report.md` and `guardrails/well-architected.guard` ready, and run:
   ```powershell
   cd "D:\project\aws project\hookpulse-aws"
   $env:Path = "$env:USERPROFILE\.local\bin;$env:LOCALAPPDATA\Programs\Amazon\AWSCLIV2;$env:Path"
   $v1Yaml = (git show v1-prototype:template.yaml) -join "`n"
   [System.IO.File]::WriteAllText("$env:TEMP\v1_template.yaml", $v1Yaml)
   cls
   ```

---

## Shot-by-Shot Script

### 0:00 – 0:25 | Act 1: The Broken v1 Prototype
- **On Screen:** Start on the **Live Webpage** (`https://pni1qm5e44.execute-api.ap-southeast-2.amazonaws.com`), click the **`v1 Baseline`** tab so the red `FAILED` events show up, then quickly show the `README.md` architecture diagram.
- **Say:**
  > "Hey everyone! This is **HookPulse**, a serverless webhook delivery service I built on AWS. When I first built version one, I did what most of us do on day one: one Lambda function taking incoming requests and sending them straight to the target server. It looked fine in basic tests, but when I tested it with real delays and failures, half of the webhooks were dropped, retries sent duplicate events, response times spiked to six seconds, and anyone could send fake requests with no signature."

### 0:25 – 1:05 | Act 2: Running the Agent Toolkit Review
- **On Screen:** Switch to **Antigravity**, show `.agents/skills/aws-well-architected-review/SKILL.md`, then slowly scroll `aws-well-architected-review-report.md` (Pillar Scorecard, Findings, Eisenhower Matrix).
- **Say:**
  > "So instead of guessing what to fix, I asked my coding agent to run the **Well-Architected Review skill from the AWS Agent Toolkit** on the project. It went through my template and Python code and gave me a prioritized checklist. Right at the top, it flagged four big issues: my API was directly tied to slow downstream servers, my Lambda permissions were way too wide, there was no duplicate protection, and I had zero alarms if something broke."

### 1:05 – 1:45 | Act 3: Fixing the Architecture + Guardrails
- **On Screen:** Briefly show `guardrails/well-architected.guard`, then switch to PowerShell and run:
  ```powershell
  cfn-guard validate --rules guardrails/well-architected.guard --data $env:TEMP\v1_template.yaml --show-summary fail
  cfn-guard validate --rules guardrails/well-architected.guard --data template.yaml --show-summary pass
  ```
- **Say:**
  > "For version two, I fixed the high-impact items first. I split ingestion and delivery with an **SQS queue** and a **dead-letter queue**, capped worker concurrency so retries never block new incoming webhooks, added duplicate checking in **DynamoDB**, locked down permissions and **HMAC** signature checks using **Parameter Store**, and added **CloudWatch alarms**. I also turned those review findings into automated **guardrail rules** in GitHub CI—you can see them fail on version one, and pass cleanly on version two."

### 1:45 – 2:35 | Act 4: Live Webpage Proof & Final Results
- **On Screen:**
  1. Switch to the **Live Webpage**, click **`v2 Hardened`**, click **`Refresh Live Events`**, and click **`Test Unsigned Spoof (Expect 401)`**.
  2. Briefly click the **CloudWatch Alarms** tab (both `OK`) and **GitHub** tab (green CI checkmark).
  3. End in PowerShell running:
     ```powershell
     python scripts/compare_benchmarks.py
     ```
- **Say:**
  > "Here is the live dashboard running in Sydney right now. Version two delivers **100 percent** of events with zero drops and blocks duplicates automatically. If I click **Test Unsigned Spoof**, it gets blocked right away with a `401` error. My CloudWatch alarms are green, GitHub CI is green, and looking at the before-and-after numbers side by side: delivery jumped from **50 percent to 100 percent**, dropped events went from **10 down to zero**, duplicates dropped to zero, and response times got **seven times faster**. Thanks for watching!"
