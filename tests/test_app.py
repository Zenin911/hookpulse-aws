import hashlib
import hmac
import json
import os
import sys
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("EVENTS_TABLE", "test-events")
os.environ.setdefault("WEBHOOK_SECRET_PARAM", "/hookpulse/webhook-secret")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import ingest  # noqa: E402
import mock_receiver  # noqa: E402
import worker  # noqa: E402

TEST_SECRET = "super-test-hmac-secret"


@pytest.fixture
def aws_env():
    with mock_aws():
        ddb = boto3.client("dynamodb", region_name="us-east-1")
        ddb.create_table(
            TableName="test-events",
            KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "event_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        sqs_client = boto3.client("sqs", region_name="us-east-1")
        q_url = sqs_client.create_queue(QueueName="test-webhook-queue")["QueueUrl"]
        ssm_client = boto3.client("ssm", region_name="us-east-1")
        ssm_client.put_parameter(
            Name="/hookpulse/webhook-secret",
            Value=TEST_SECRET,
            Type="SecureString",
        )

        os.environ["EVENTS_TABLE"] = "test-events"
        os.environ["WEBHOOK_QUEUE_URL"] = q_url
        os.environ["WEBHOOK_SECRET_PARAM"] = "/hookpulse/webhook-secret"

        ingest._SECRET_CACHE["value"] = None
        ingest._SECRET_CACHE["loaded_at"] = 0.0
        ingest.dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        ingest.sqs = sqs_client
        ingest.ssm = ssm_client
        worker.dynamodb = ingest.dynamodb

        yield {
            "table": ingest.dynamodb.Table("test-events"),
            "sqs": sqs_client,
            "queue_url": q_url,
        }


def _signed_event(method: str, path: str, body: dict | None = None, sign: bool = True) -> dict:
    raw = json.dumps(body) if body is not None else ""
    headers = {"Content-Type": "application/json"}
    if sign and body is not None:
        sig = hmac.new(TEST_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest()
        headers["X-HookPulse-Signature"] = f"sha256={sig}"
    return {
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "headers": headers,
        "body": raw if body is not None else None,
    }


class _FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_ingest_rejects_unsigned_spoof(aws_env):
    resp = ingest.lambda_handler(
        _signed_event("POST", "/webhooks", {"event_id": "spoof-1", "target_url": "https://example.com"}, sign=False),
        None,
    )
    assert resp["statusCode"] == 401


def test_ingest_queues_and_deduplicates_idempotently(aws_env):
    payload = {"event_id": "evt-100", "target_url": "https://example.com/hook", "data": {"ok": True}}
    resp1 = ingest.lambda_handler(_signed_event("POST", "/webhooks", payload), None)
    assert resp1["statusCode"] == 202
    assert json.loads(resp1["body"])["status"] == "QUEUED"

    # Duplicate retry must be deduplicated without enqueueing a second SQS message
    resp2 = ingest.lambda_handler(_signed_event("POST", "/webhooks", payload), None)
    assert resp2["statusCode"] == 200
    assert json.loads(resp2["body"])["deduplicated"] is True

    msgs = aws_env["sqs"].receive_message(QueueUrl=aws_env["queue_url"], MaxNumberOfMessages=10).get("Messages", [])
    assert len(msgs) == 1


def test_worker_partial_batch_failure_and_delivery(aws_env):
    payload_ok = {"event_id": "evt-ok", "target_url": "https://example.com/ok", "data": {}}
    payload_fail = {"event_id": "evt-fail", "target_url": "https://example.com/fail", "data": {}}
    ingest.lambda_handler(_signed_event("POST", "/webhooks", payload_ok), None)
    ingest.lambda_handler(_signed_event("POST", "/webhooks", payload_fail), None)

    sqs_event = {
        "Records": [
            {"messageId": "msg-1", "body": json.dumps(payload_ok)},
            {"messageId": "msg-2", "body": json.dumps(payload_fail)},
        ]
    }

    with patch("urllib.request.urlopen", side_effect=[_FakeResponse(), TimeoutError("downstream timeout")]):
        result = worker.lambda_handler(sqs_event, None)

    assert result == {"batchItemFailures": [{"itemIdentifier": "msg-2"}]}
    ok_item = aws_env["table"].get_item(Key={"event_id": "evt-ok"})["Item"]
    fail_item = aws_env["table"].get_item(Key={"event_id": "evt-fail"})["Item"]
    assert ok_item["status"] == "DELIVERED"
    assert int(ok_item["successful_deliveries"]) == 1
    assert fail_item["status"] == "RETRYING"


def test_mock_receiver_returns_ok():
    resp = mock_receiver.lambda_handler({"queryStringParameters": {"fail_rate": "0", "delay_ms": "0"}}, None)
    assert resp["statusCode"] == 200


def test_dashboard_returns_html():
    resp = ingest.lambda_handler(_signed_event("GET", "/", sign=False), None)
    assert resp["statusCode"] == 200
    assert "HookPulse v2" in resp["body"]
    assert "Cache-Control" in resp["headers"]


def test_list_events_sorted_newest_first(aws_env):
    aws_env["table"].put_item(Item={"event_id": "v2-old", "status": "DELIVERED", "updated_at": 100})
    aws_env["table"].put_item(Item={"event_id": "v2-new", "status": "DELIVERED", "updated_at": 200})
    resp = ingest.lambda_handler(_signed_event("GET", "/events", sign=False), None)
    assert resp["statusCode"] == 200
    events = json.loads(resp["body"])["events"]
    assert [e["event_id"] for e in events] == ["v2-new", "v2-old"]
