import random
import time

from common import json_response


def lambda_handler(event: dict, context) -> dict:
    """Isolated chaos receiver endpoint with zero DB/SQS IAM privileges ([SEC03-BP01])."""
    params = event.get("queryStringParameters") or {}
    fail_rate = float(params.get("fail_rate", "0"))
    delay_ms = int(params.get("delay_ms", "0"))

    if delay_ms > 0:
        time.sleep(min(delay_ms, 3500) / 1000.0)

    if fail_rate > 0 and random.random() < fail_rate:
        return json_response(500, {"ok": False, "simulated": "downstream_error"})

    return json_response(200, {"ok": True})
