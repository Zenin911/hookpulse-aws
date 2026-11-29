import json
import os
import random
import time
import urllib.error
import urllib.request
import uuid

import boto3

dynamodb = boto3.resource("dynamodb")


def _table():
    return dynamodb.Table(os.environ["EVENTS_TABLE"])


def _response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


def handle_post_webhook(event: dict) -> dict:
    """v1 prototype: no HMAC verification, no idempotency, synchronous delivery."""
    try:
        payload = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid JSON body"})

    event_id = payload.get("event_id") or str(uuid.uuid4())
    target_url = payload.get("target_url")
    if not target_url:
        return _response(400, {"error": "target_url is required"})

    print(f"Received webhook {event_id} for {target_url}")

    table = _table()
    # Flaw: Blind overwrite / no idempotency check; increments delivery_attempts blindly.
    existing = table.get_item(Key={"event_id": event_id}).get("Item")
    attempts = int(existing.get("delivery_attempts", 0)) if existing else 0
    attempts += 1

    # Flaw: Synchronous downstream HTTP call inside API request with no queue/DLQ.
    status = "DELIVERED"
    error_detail = None
    try:
        req = urllib.request.Request(
            target_url,
            data=json.dumps({"event_id": event_id, "data": payload.get("data", {})}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=2.2) as resp:
            if resp.status >= 400:
                status = "FAILED"
                error_detail = f"HTTP {resp.status}"
    except Exception as exc:
        status = "FAILED"
        error_detail = str(exc)
        print(f"Delivery failed for {event_id}: {error_detail}")

    table.put_item(
        Item={
            "event_id": event_id,
            "target_url": target_url,
            "status": status,
            "delivery_attempts": attempts,
            "error": error_detail or "",
            "updated_at": int(time.time()),
        }
    )

    if status == "FAILED":
        return _response(
            502,
            {
                "event_id": event_id,
                "status": status,
                "delivery_attempts": attempts,
                "error": error_detail,
            },
        )

    return _response(
        200,
        {
            "event_id": event_id,
            "status": status,
            "delivery_attempts": attempts,
        },
    )


def handle_list_events() -> dict:
    items = _table().scan(Limit=200).get("Items", [])
    clean = [
        {
            "event_id": item["event_id"],
            "status": item.get("status"),
            "delivery_attempts": int(item.get("delivery_attempts", 0)),
            "error": item.get("error", ""),
        }
        for item in items
    ]
    return _response(200, {"count": len(clean), "events": clean})


def handle_mock_receiver(event: dict) -> dict:
    """Built-in flaky/slow receiver endpoint for reproducible chaos testing."""
    params = event.get("queryStringParameters") or {}
    fail_rate = float(params.get("fail_rate", "0"))
    delay_ms = int(params.get("delay_ms", "0"))

    if delay_ms > 0:
        time.sleep(min(delay_ms, 2800) / 1000.0)

    if fail_rate > 0 and random.random() < fail_rate:
        return _response(500, {"ok": False, "simulated": "downstream_error"})

    return _response(200, {"ok": True})


def lambda_handler(event: dict, context) -> dict:
    route_key = event.get("routeKey") or ""
    raw_path = event.get("rawPath") or ""
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    )

    if route_key == "POST /webhooks" or (method == "POST" and raw_path.endswith("/webhooks")):
        return handle_post_webhook(event)
    if route_key == "GET /events" or (method == "GET" and raw_path.endswith("/events")):
        return handle_list_events()
    if route_key == "POST /mock-receiver" or (method == "POST" and raw_path.endswith("/mock-receiver")):
        return handle_mock_receiver(event)

    return _response(404, {"error": f"Unknown route: {method} {raw_path}"})
