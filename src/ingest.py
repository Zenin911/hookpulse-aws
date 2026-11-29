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


def lambda_handler(event: dict, context) -> dict:
    route_key = event.get("routeKey") or ""
    raw_path = event.get("rawPath") or ""
    method = (
        event.get("requestContext", {}).get("http", {}).get("method")
        or event.get("httpMethod")
        or ""
    )
    request_id = getattr(context, "aws_request_id", None) or str(uuid.uuid4())

    if route_key == "POST /webhooks" or (method == "POST" and raw_path.endswith("/webhooks")):
        return handle_post_webhook(event, request_id)
    if route_key == "GET /events" or (method == "GET" and raw_path.endswith("/events")):
        return handle_list_events()

    return json_response(404, {"error": f"Unknown route: {method} {raw_path}"})
