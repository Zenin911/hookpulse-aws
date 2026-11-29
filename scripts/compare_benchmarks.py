import json
import sys


def load(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main() -> None:
    try:
        v1 = load("benchmark_v1.json")
        v2 = load("benchmark_v2.json")
    except FileNotFoundError as exc:
        print(f"Missing benchmark file: {exc}", file=sys.stderr)
        sys.exit(1)

    rows = [
        ("Delivery Success Rate", f"{v1['delivery_success_pct']}% ({v1['delivered']}/{v1['unique_events']})", f"{v2['delivery_success_pct']}% ({v2['delivered']}/{v2['unique_events']})"),
        ("Dropped / Failed Events", str(v1["dropped_failed"]), str(v2["dropped_failed"])),
        ("Duplicate Deliveries", f"{v1['duplicate_deliveries']}/5", f"{v2['duplicate_deliveries']}/5"),
        ("API 5xx Errors", f"{v1['api_5xx_errors']}/25", f"{v2['api_5xx_errors']}/25"),
        ("Ingest Latency p50", f"{v1['ingest_p50_ms']} ms", f"{v2['ingest_p50_ms']} ms"),
        ("Ingest Latency p95", f"{v1['ingest_p95_ms']} ms", f"{v2['ingest_p95_ms']} ms"),
        ("Unsigned Spoof Blocked", str(v1["unsigned_spoof_blocked"]), str(v2["unsigned_spoof_blocked"])),
    ]

    w1, w2, w3 = 26, 22, 22
    sep = f"+-{'-'*w1}-+-{'-'*w2}-+-{'-'*w3}-+"
    print("\nHookPulse: Before (v1) vs After (v2) Live AWS Chaos Benchmark")
    print(sep)
    print(f"| {'Metric':<{w1}} | {'v1 (Prototype)':<{w2}} | {'v2 (Well-Architected)':<{w3}} |")
    print(sep)
    for m, a, b in rows:
        print(f"| {m:<{w1}} | {a:<{w2}} | {b:<{w3}} |")
    print(sep + "\n")


if __name__ == "__main__":
    main()
