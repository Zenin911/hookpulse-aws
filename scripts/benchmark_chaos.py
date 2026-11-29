import argparse
import concurrent.futures
import hashlib
import hmac
import json
import statistics
import time
import uuid

import requests


def sign_payload(secret: str, raw_body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def send_webhook(
    session: requests.Session,
    api_url: str,
    event_id: str,
    target_url: str,
    secret: str | None,
    attempt_index: int,
) -> dict:
    payload = {
        "event_id": event_id,
        "target_url": target_url,
        "data": {"order_id": f"ord-{event_id[:8]}", "attempt_sent": attempt_index},
    }
    raw_body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-HookPulse-Signature"] = sign_payload(secret, raw_body)

    start = time.perf_counter()
    try:
        resp = session.post(
            f"{api_url.rstrip('/')}/webhooks",
            data=raw_body,
            headers=headers,
            timeout=15,
        )
        latency_ms = (time.perf_counter() - start) * 1000
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text}
        return {
            "event_id": event_id,
            "http_status": resp.status_code,
            "latency_ms": latency_ms,
            "body": body,
        }
    except Exception as exc:
        latency_ms = (time.perf_counter() - start) * 1000
        return {
            "event_id": event_id,
            "http_status": 0,
            "latency_ms": latency_ms,
            "body": {"error": str(exc)},
        }


def main():
    parser = argparse.ArgumentParser(description="HookPulse Chaos & Load Benchmark")
    parser.add_argument("--api-url", required=True, help="Deployed HookPulse API base URL")
    parser.add_argument("--label", default="v1", help="Run label (e.g., v1 or v2)")
    parser.add_argument("--count", type=int, default=20, help="Unique events to send")
    parser.add_argument("--duplicates", type=int, default=5, help="Duplicate event retries to send")
    parser.add_argument("--fail-rate", type=float, default=0.4, help="Simulated downstream failure rate")
    parser.add_argument("--delay-ms", type=int, default=1200, help="Simulated downstream latency ms")
    parser.add_argument("--secret", default="", help="HMAC signing secret (used in v2)")
    parser.add_argument("--wait-secs", type=int, default=0, help="Seconds to wait for async worker drain")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent client threads")
    args = parser.parse_args()

    api_url = args.api_url.rstrip("/")
    run_tag = uuid.uuid4().hex[:6]
    unique_ids = [f"{args.label}-{run_tag}-{i:02d}" for i in range(args.count)]

    # First 5 events simulate a slow downstream spike (2600ms); rest use configured delay_ms
    jobs = []
    for idx, eid in enumerate(unique_ids):
        d_ms = 2600 if idx < min(4, len(unique_ids)) else args.delay_ms
        target = f"{api_url}/mock-receiver?fail_rate={args.fail_rate}&delay_ms={d_ms}"
        jobs.append((eid, target, 1))

    # Add duplicate webhook deliveries (simulating provider retries)
    for eid in unique_ids[: args.duplicates]:
        target = f"{api_url}/mock-receiver?fail_rate=0&delay_ms=100"
        jobs.append((eid, target, 2))

    print(f"\n=== HookPulse Chaos Benchmark [{args.label}] ===")
    print(f"API URL       : {api_url}")
    print(f"Unique Events : {args.count} | Duplicate Retries: {args.duplicates}")
    print(f"Chaos Profile : fail_rate={args.fail_rate}, delay_ms={args.delay_ms} (+4 slow spikes @ 2600ms)\n")

    session = requests.Session()
    # Warm up connection & Lambda runtime
    try:
        session.get(f"{api_url}/events", timeout=10)
    except Exception:
        pass

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [
            pool.submit(send_webhook, session, api_url, eid, target, args.secret or None, attempt)
            for eid, target, attempt in jobs
        ]
        for fut in concurrent.futures.as_completed(futures):
            results.append(fut.result())

    # Test unauthenticated spoofing attempt
    spoof_resp = send_webhook(
        session,
        api_url,
        f"{args.label}-spoof-{run_tag}",
        f"{api_url}/mock-receiver",
        secret=None,
        attempt_index=1,
    )
    spoof_blocked = spoof_resp["http_status"] in (401, 403)

    if args.wait_secs > 0:
        print(f"Waiting {args.wait_secs}s for async SQS workers + retries to settle...")
        time.sleep(args.wait_secs)

    events_resp = requests.get(f"{api_url}/events", timeout=15).json()
    by_id = {e["event_id"]: e for e in events_resp.get("events", [])}

    delivered = sum(1 for eid in unique_ids if by_id.get(eid, {}).get("status") == "DELIVERED")
    failed = sum(1 for eid in unique_ids if by_id.get(eid, {}).get("status") == "FAILED")
    dlq_or_pending = len(unique_ids) - delivered - failed
    duplicates_processed = sum(
        1
        for eid in unique_ids[: args.duplicates]
        if int(
            by_id.get(eid, {}).get(
                "successful_deliveries",
                by_id.get(eid, {}).get("delivery_attempts", 0),
            )
        )
        > 1
        and by_id.get(eid, {}).get("status") == "DELIVERED"
    )

    latencies = sorted(r["latency_ms"] for r in results)
    p50 = statistics.median(latencies)
    p95 = latencies[max(0, int(len(latencies) * 0.95) - 1)]
    http_5xx = sum(1 for r in results if r["http_status"] >= 500 or r["http_status"] == 0)

    summary = {
        "label": args.label,
        "unique_events": args.count,
        "delivered": delivered,
        "dropped_failed": failed,
        "in_flight_or_dlq": dlq_or_pending,
        "delivery_success_pct": round((delivered / args.count) * 100, 1),
        "duplicate_deliveries": duplicates_processed,
        "api_5xx_errors": http_5xx,
        "ingest_p50_ms": round(p50, 1),
        "ingest_p95_ms": round(p95, 1),
        "unsigned_spoof_blocked": spoof_blocked,
    }

    print("Results:")
    print(f"  Delivery Success Rate : {summary['delivery_success_pct']}% ({delivered}/{args.count})")
    print(f"  Dropped / Failed      : {failed}")
    print(f"  Duplicate Deliveries  : {duplicates_processed}/{args.duplicates}")
    print(f"  API 5xx Errors        : {http_5xx}/{len(results)}")
    print(f"  Ingest Latency p50/p95: {summary['ingest_p50_ms']} ms / {summary['ingest_p95_ms']} ms")
    print(f"  Unsigned Spoof Blocked: {spoof_blocked}")

    out_path = f"benchmark_{args.label}.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved metrics to {out_path}")


if __name__ == "__main__":
    main()
