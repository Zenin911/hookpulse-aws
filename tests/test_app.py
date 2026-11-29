import json
import os
from unittest.mock import patch

import boto3
import pytest
from moto import mock_aws

import sys
os.environ.setdefault("AWS_DEFAULT_REGION", "us-east-1")
os.environ.setdefault("EVENTS_TABLE", "test-events")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import app  # noqa: E402


@pytest.fixture
def ddb_table():
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(
            TableName="test-events",
            KeySchema=[{"AttributeName": "event_id", "KeyType": "HASH"}],
            AttributeDefinitions=[{"AttributeName": "event_id", "AttributeType": "S"}],
            BillingMode="PAY_PER_REQUEST",
        )
        os.environ["EVENTS_TABLE"] = "test-events"
        app.dynamodb = boto3.resource("dynamodb", region_name="us-east-1")
        yield app.dynamodb.Table("test-events")


def _api_event(method: str, path: str, body: dict | None = None) -> dict:
    return {
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "requestContext": {"http": {"method": method}},
        "body": json.dumps(body) if body is not None else None,
    }


class _FakeResponse:
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_webhook_delivery_success(ddb_table):
    with patch("urllib.request.urlopen", return_value=_FakeResponse()):
        resp = app.lambda_handler(
            _api_event("POST", "/webhooks", {"event_id": "evt-1", "target_url": "https://example.com/hook"}),
            None,
        )
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["status"] == "DELIVERED"
    assert body["delivery_attempts"] == 1


def test_webhook_drops_on_downstream_failure(ddb_table):
    with patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
        resp = app.lambda_handler(
            _api_event("POST", "/webhooks", {"event_id": "evt-2", "target_url": "https://example.com/slow"}),
            None,
        )
    assert resp["statusCode"] == 502
    body = json.loads(resp["body"])
    assert body["status"] == "FAILED"


def test_list_events(ddb_table):
    with patch("urllib.request.urlopen", return_value=_FakeResponse()):
        app.lambda_handler(
            _api_event("POST", "/webhooks", {"event_id": "evt-3", "target_url": "https://example.com/hook"}),
            None,
        )
    resp = app.lambda_handler(_api_event("GET", "/events"), None)
    assert resp["statusCode"] == 200
    assert json.loads(resp["body"])["count"] == 1
