"""Tiny HTTP server that sends SMS via Termux:API.

Run on a phone inside Termux, expose on the LAN, POST to /send.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import time
from typing import Any

from flask import Flask, jsonify, request

LOG = logging.getLogger("sms_server")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)

app = Flask(__name__)

TOKEN = os.environ.get("SMS_TOKEN", "")
DEFAULT_SLOT = int(os.environ.get("SMS_DEFAULT_SLOT", "1"))  # 0=SIM1, 1=SIM2
PORT = int(os.environ.get("SMS_PORT", "8088"))
SEND_TIMEOUT = int(os.environ.get("SMS_SEND_TIMEOUT", "20"))


def _auth_ok(req) -> bool:
    if not TOKEN:
        # No token configured = refuse everything. Fail closed.
        return False
    return req.headers.get("X-Token") == TOKEN


def _run(cmd: list[str], timeout: int) -> tuple[int, str, str]:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


@app.get("/health")
def health() -> Any:
    return jsonify(ok=True, ts=int(time.time()))


@app.post("/send")
def send() -> Any:
    if not _auth_ok(request):
        return jsonify(error="unauthorized"), 401

    try:
        data = request.get_json(force=True, silent=False) or {}
    except Exception:
        return jsonify(error="invalid json"), 400

    number = (data.get("number") or "").strip()
    message = data.get("message")
    slot = data.get("slot", DEFAULT_SLOT)

    if not number or not isinstance(message, str) or not message:
        return jsonify(error="'number' and 'message' are required"), 400
    if not (number.startswith("+") or number.isdigit()):
        return jsonify(error="number must be E.164 or digits only"), 400
    try:
        slot_int = int(slot)
    except (TypeError, ValueError):
        return jsonify(error="slot must be 0 or 1"), 400
    if slot_int not in (0, 1):
        return jsonify(error="slot must be 0 or 1"), 400

    cmd = ["termux-sms-send", "-n", number, "-s", str(slot_int), message]
    LOG.info("send number=%s slot=%s len=%s", number, slot_int, len(message))

    try:
        rc, out, err = _run(cmd, SEND_TIMEOUT)
    except FileNotFoundError:
        return jsonify(error="termux-sms-send not found; install termux-api"), 500
    except subprocess.TimeoutExpired:
        return jsonify(error="send timed out"), 504

    if rc != 0:
        return jsonify(error=err or out or f"exit {rc}"), 500
    return jsonify(ok=True)


@app.get("/inbox")
def inbox() -> Any:
    """Read recent inbox messages. Useful for polling OTP replies."""
    if not _auth_ok(request):
        return jsonify(error="unauthorized"), 401

    try:
        limit = int(request.args.get("limit", "10"))
    except ValueError:
        return jsonify(error="limit must be int"), 400
    limit = max(1, min(limit, 100))

    cmd = ["termux-sms-list", "-l", str(limit), "-t", "inbox"]
    try:
        rc, out, err = _run(cmd, SEND_TIMEOUT)
    except FileNotFoundError:
        return jsonify(error="termux-sms-list not found; install termux-api"), 500
    except subprocess.TimeoutExpired:
        return jsonify(error="list timed out"), 504

    if rc != 0:
        return jsonify(error=err or out or f"exit {rc}"), 500
    try:
        return jsonify(messages=json.loads(out or "[]"))
    except json.JSONDecodeError:
        return jsonify(error="failed to parse termux-sms-list output", raw=out), 500


def _lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit(
            "SMS_TOKEN env var is required. Example:\n"
            "  SMS_TOKEN=$(openssl rand -hex 16) python sms_server.py"
        )
    LOG.info("Listening on http://%s:%s (LAN)", _lan_ip(), PORT)
    app.run(host="0.0.0.0", port=PORT, threaded=True)
