"""One physical request ledger for the model, hedges and private review.

Reserve requested output and input bytes even for cancelled calls or unknown
usage. These are admission limits, not an estimate of a provider's invoice.
"""
import json
import time

MAX_CALLS = 32
MAX_SECONDS = 1200
MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_REQUESTED_OUTPUT = 32 * 16384
RECOVERY_SECONDS = 240


class TurnLimit(RuntimeError):
    def __init__(self, reason, detail):
        self.reason = reason
        super().__init__(f"This turn reached its {detail}. Saved work remains available. "
                         "Retry this question to resume the unfinished step.")


def remaining_seconds(config):
    now = time.monotonic()
    return config.setdefault("_turn_deadline", now + MAX_SECONDS) - now


def reserve_request(config, body):
    if remaining_seconds(config) <= 0:
        raise TurnLimit("turn_deadline", "total time limit")
    if config.get("model_requests", 0) >= MAX_CALLS:
        raise TurnLimit("physical_calls", "32-call recovery limit")
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":"), default=str)
    size = len(payload.encode("utf-8"))
    total = config.get("_request_bytes", 0) + size
    if total > MAX_INPUT_BYTES:
        raise TurnLimit("input_bytes", "cumulative model input allowance")
    requested = body.get("max_tokens") or body.get("max_completion_tokens")
    # Legacy routes may omit the parameter. Reserve conservatively without
    # sending an untested parameter to those services.
    output = config.get("_requested_output", 0) + (requested or 16384)
    if output > MAX_REQUESTED_OUTPUT:
        raise TurnLimit("output_allowance", "cumulative model output allowance")
    if config.get("limited"):
        from runtime.access import accounts
        accounts().reserve_model_request()
    config["model_requests"] = config.get("model_requests", 0) + 1
    config["_request_bytes"] = total
    config["_requested_output"] = output
    return {"physical_request": config["model_requests"], "request_bytes": size,
            "turn_input_bytes": total, "turn_reserved_output_tokens": output,
            "turn_remaining_seconds": round(max(0, remaining_seconds(config)), 2)}
