import datetime
import json


def log_event(level: str, event_name: str, **fields) -> None:
    record = {
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "level": level,
        "service": "hookpulse",
        "event": event_name,
        **fields,
    }
    print(json.dumps(record, default=str))


def json_response(status_code: int, body: dict) -> dict:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }
