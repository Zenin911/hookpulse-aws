import hashlib
import hmac
import json
import os
import time
import uuid

import boto3
from botocore.exceptions import ClientError

from common import json_response, log_event

dynamodb = boto3.resource("dynamodb")
sqs = boto3.client("sqs")
ssm = boto3.client("ssm")

_SECRET_CACHE = {"value": None, "loaded_at": 0.0}
_CACHE_TTL_SECS = 300


def _get_webhook_secret() -> str:
    now = time.time()
    if _SECRET_CACHE["value"] and (now - _SECRET_CACHE["loaded_at"]) < _CACHE_TTL_SECS:
        return _SECRET_CACHE["value"]

    param_name = os.environ["WEBHOOK_SECRET_PARAM"]
    resp = ssm.get_parameter(Name=param_name, WithDecryption=True)
    secret = resp["Parameter"]["Value"]
    _SECRET_CACHE["value"] = secret
    _SECRET_CACHE["loaded_at"] = now
    return secret


def _verify_signature(headers: dict, raw_body: bytes) -> bool:
    normalized = {k.lower(): v for k, v in (headers or {}).items()}
    sig_header = normalized.get("x-hookpulse-signature", "")
    if not sig_header.startswith("sha256="):
        return False

    secret = _get_webhook_secret()
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig_header, expected)


def handle_post_webhook(event: dict, request_id: str) -> dict:
    raw_text = event.get("body") or ""
    raw_bytes = raw_text.encode("utf-8")

    # [SEC02-BP01 / SEC09-BP01] Authenticate callers via HMAC-SHA256 using SSM SecureString
    if not _verify_signature(event.get("headers") or {}, raw_bytes):
        log_event("WARN", "webhook_unauthorized", request_id=request_id)
        return json_response(401, {"error": "Invalid or missing X-HookPulse-Signature"})

    try:
        payload = json.loads(raw_text or "{}")
    except json.JSONDecodeError:
        return json_response(400, {"error": "Invalid JSON body"})

    event_id = payload.get("event_id") or str(uuid.uuid4())
    target_url = payload.get("target_url")
    if not target_url or not str(target_url).startswith(("http://", "https://")):
        return json_response(400, {"error": "Valid target_url (http/https) is required"})

    table = dynamodb.Table(os.environ["EVENTS_TABLE"])
    now = int(time.time())
    ttl_seconds = 7 * 24 * 3600

    # [REL04-BP04] Atomic idempotency check prevents duplicate deliveries
    try:
        table.put_item(
            Item={
                "event_id": event_id,
                "target_url": target_url,
                "status": "QUEUED",
                "delivery_attempts": 0,
                "successful_deliveries": 0,
                "error": "",
                "created_at": now,
                "updated_at": now,
                "expires_at": now + ttl_seconds,
            },
            ConditionExpression="attribute_not_exists(event_id)",
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            table.update_item(
                Key={"event_id": event_id},
                UpdateExpression="ADD duplicate_requests_blocked :one",
                ExpressionAttributeValues={":one": 1},
            )
            log_event("INFO", "webhook_deduplicated", event_id=event_id, request_id=request_id)
            return json_response(200, {"event_id": event_id, "status": "DEDUPLICATED", "deduplicated": True})
        raise

    # [REL04-BP02] Decouple ingestion from downstream HTTP delivery via Amazon SQS
    sqs.send_message(
        QueueUrl=os.environ["WEBHOOK_QUEUE_URL"],
        MessageBody=json.dumps(
            {
                "event_id": event_id,
                "target_url": target_url,
                "data": payload.get("data", {}),
                "correlation_id": request_id,
            }
        ),
    )

    log_event("INFO", "webhook_queued", event_id=event_id, request_id=request_id)
    return json_response(202, {"event_id": event_id, "status": "QUEUED"})


def handle_list_events() -> dict:
    table = dynamodb.Table(os.environ["EVENTS_TABLE"])
    items = table.scan(Limit=200).get("Items", [])
    clean = [
        {
            "event_id": item["event_id"],
            "status": item.get("status"),
            "delivery_attempts": int(item.get("delivery_attempts", 0)),
            "successful_deliveries": int(item.get("successful_deliveries", 0)),
            "duplicate_requests_blocked": int(item.get("duplicate_requests_blocked", 0)),
            "error": item.get("error", ""),
        }
        for item in items
    ]
    return json_response(200, {"count": len(clean), "events": clean})


def handle_dashboard() -> dict:
    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>HookPulse v2 — Live AWS Observability</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0b1020; color: #e5e7eb; margin: 0; padding: 2rem; }
    .wrap { max-width: 960px; margin: 0 auto; }
    h1 { margin: 0 0 .25rem; font-size: 1.6rem; color: #fff; }
    .sub { color: #9ca3af; margin-bottom: 1.5rem; font-size: .95rem; }
    .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }
    .card { background: #131b2e; border: 1px solid #24304d; border-radius: 10px; padding: 1rem; }
    .label { color: #9ca3af; font-size: .8rem; text-transform: uppercase; letter-spacing: .04em; }
    .val { font-size: 1.7rem; font-weight: 700; margin-top: .35rem; color: #34d399; }
    .controls { display: flex; gap: .75rem; margin-bottom: 1rem; align-items: center; }
    button { background: #2563eb; color: #fff; border: 0; border-radius: 6px; padding: .55rem 1rem; cursor: pointer; font-weight: 600; }
    button.sec { background: #374151; }
    #spoofMsg { font-size: .9rem; color: #fbbf24; }
    table { width: 100%; border-collapse: collapse; background: #131b2e; border-radius: 10px; overflow: hidden; }
    th, td { text-align: left; padding: .7rem .9rem; border-bottom: 1px solid #24304d; font-size: .88rem; }
    th { background: #1b2540; color: #93c5fd; }
    .badge { padding: .15rem .5rem; border-radius: 999px; font-size: .75rem; font-weight: 600; }
    .DELIVERED { background: #064e3b; color: #6ee7b7; }
    .FAILED { background: #7f1d1d; color: #fca5a5; }
    .QUEUED, .RETRYING { background: #78350f; color: #fcd34d; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>HookPulse v2 — Live Serverless Webhook Engine</h1>
    <div class="sub">AWS Well-Architected Hardened Build (SQS + DLQ, DynamoDB Idempotency, HMAC Auth, CloudWatch Alarms)</div>
    <div class="cards">
      <div class="card"><div class="label">Total Events</div><div class="val" id="total">-</div></div>
      <div class="card"><div class="label">Delivered</div><div class="val" id="delivered">-</div></div>
      <div class="card"><div class="label">Duplicates Blocked</div><div class="val" id="dupes">-</div></div>
      <div class="card"><div class="label">Failed / Dropped</div><div class="val" id="failed">-</div></div>
    </div>
    <div class="controls">
      <button onclick="loadEvents()">Refresh Live Events</button>
      <button class="sec" onclick="testSpoof()">Test Unsigned Spoof (Expect 401)</button>
      <span id="spoofMsg"></span>
    </div>
    <table>
      <thead><tr><th>Event ID</th><th>Status</th><th>Attempts</th><th>Successful Deliveries</th><th>Dupes Blocked</th></tr></thead>
      <tbody id="rows"><tr><td colspan="5">Loading...</td></tr></tbody>
    </table>
  </div>
  <script>
    async function loadEvents() {
      const res = await fetch('/events');
      const data = await res.json();
      const evs = (data.events || []).slice(0, 40);
      document.getElementById('total').textContent = data.count ?? evs.length;
      document.getElementById('delivered').textContent = evs.filter(e => e.status === 'DELIVERED').length;
      document.getElementById('failed').textContent = evs.filter(e => e.status === 'FAILED').length;
      document.getElementById('dupes').textContent = evs.reduce((a, e) => a + (e.duplicate_requests_blocked || 0), 0);
      const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
      const tbody = document.getElementById('rows');
      tbody.innerHTML = evs.map(e =>
        `<tr><td>${esc(e.event_id)}</td><td><span class="badge ${esc(e.status)}">${esc(e.status)}</span></td><td>${esc(e.delivery_attempts)}</td><td>${esc(e.successful_deliveries ?? '-')}</td><td>${esc(e.duplicate_requests_blocked ?? 0)}</td></tr>`
      ).join('') || '<tr><td colspan="5">No events yet.</td></tr>';
    }
    async function testSpoof() {
      const res = await fetch('/webhooks', { method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({event_id:'browser-spoof', target_url:'https://example.com'}) });
      const body = await res.json();
      document.getElementById('spoofMsg').textContent = `HTTP ${res.status}: ${body.error || JSON.stringify(body)}`;
    }
    loadEvents();
  </script>
</body>
</html>"""
    return {
        "statusCode": 200,
        "headers": {
            "Content-Type": "text/html; charset=utf-8",
            "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'",
        },
        "body": html,
    }


def lambda_handler(event: dict, context) -> dict:
    route_key = event.get("routeKey") or ""
    raw_path = event.get("rawPath") or ""
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    )
    request_id = getattr(context, "aws_request_id", None) or str(uuid.uuid4())

    if route_key == "GET /" or (method == "GET" and raw_path in ("", "/")):
        return handle_dashboard()
    if route_key == "POST /webhooks" or (method == "POST" and raw_path.endswith("/webhooks")):
        return handle_post_webhook(event, request_id)
    if route_key == "GET /events" or (method == "GET" and raw_path.endswith("/events")):
        return handle_list_events()

    return json_response(404, {"error": f"Unknown route: {method} {raw_path}"})
