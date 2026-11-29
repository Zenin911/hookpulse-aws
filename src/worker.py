import json
import os
import time
import urllib.error
import urllib.request

import boto3

from common import log_event

dynamodb = boto3.resource("dynamodb")


def _deliver_one(record: dict) -> bool:
    body = json.loads(record["body"])
    event_id = body["event_id"]
    target_url = body["target_url"]
    correlation_id = body.get("correlation_id", "")
    table = dynamodb.Table(os.environ["EVENTS_TABLE"])

    try:
        req = urllib.request.Request(
            target_url,
            data=json.dumps({"event_id": event_id, "data": body.get("data", {})}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "X-HookPulse-Event-Id": event_id,
                "X-Correlation-Id": correlation_id,
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=4.0) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"HTTP {resp.status}")

        table.update_item(
            Key={"event_id": event_id},
            UpdateExpression=(
                "SET #s = :s, updated_at = :u, #e = :e "
                "ADD delivery_attempts :one, successful_deliveries :one"
            ),
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={
                ":s": "DELIVERED",
                ":u": int(time.time()),
                ":e": "",
                ":one": 1,
            },
        )
        log_event("INFO", "webhook_delivered", event_id=event_id, correlation_id=correlation_id)
        return True
    except Exception as exc:
        table.update_item(
            Key={"event_id": event_id},
            UpdateExpression="SET #s = :s, updated_at = :u, #e = :e ADD delivery_attempts :one",
            ExpressionAttributeNames={"#s": "status", "#e": "error"},
            ExpressionAttributeValues={
                ":s": "RETRYING",
                ":u": int(time.time()),
                ":e": str(exc)[:240],
                ":one": 1,
            },
        )
        log_event(
            "WARN",
            "webhook_delivery_retry",
            event_id=event_id,
            correlation_id=correlation_id,
            error=str(exc),
        )
        return False


def lambda_handler(event: dict, context) -> dict:
    """SQS worker with Partial Batch Failure reporting ([REL04-BP02 / REL05-BP04])."""
    failures = []
    for record in event.get("Records", []):
        if not _deliver_one(record):
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
