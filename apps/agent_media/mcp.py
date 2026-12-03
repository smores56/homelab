"""The MCP endpoint: JSON-RPC 2.0 over HTTP POST.

The transport is the request/response half of streamable HTTP: one JSON-RPC
message per POST, answered with ``application/json``. The parameters below are
the ones this server refuses to answer by silence; a tool that is not enabled
is a JSON-RPC error like any other unknown method, so a caller cannot tell a
disabled tool from a missing one.
"""

from __future__ import annotations

import json

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "agent-media"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _result(request_id, result):
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _dumps(message):
    return json.dumps(message, separators=(",", ":")).encode("utf-8")


def _initialize():
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"tools": {}},
        "serverInfo": {"name": SERVER_NAME, "version": "0.1.0"},
    }


def handle(payload):
    """Answer one POST body: ``(http status, response body or None)``."""
    try:
        message = json.loads(payload)
    except json.JSONDecodeError, UnicodeDecodeError:
        return 400, _dumps(_error(None, PARSE_ERROR, "parse error"))
    if not isinstance(message, dict):
        return 400, _dumps(_error(None, INVALID_REQUEST, "a single request object is required"))
    if message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        return 400, _dumps(_error(message.get("id"), INVALID_REQUEST, "invalid request"))

    method = message["method"]
    request_id = message.get("id")
    if "id" not in message:
        # A notification is answered with no body: there is nothing to correlate.
        return _NOTIFICATION_STATUS, None

    if method == "initialize":
        return 200, _dumps(_result(request_id, _initialize()))
    if method == "ping":
        return 200, _dumps(_result(request_id, {}))
    if method == "tools/list":
        return 200, _dumps(_result(request_id, {"tools": []}))
    if method == "tools/call":
        return 200, _dumps(_error(request_id, INVALID_PARAMS, "unknown tool"))
    return 200, _dumps(_error(request_id, METHOD_NOT_FOUND, f"unknown method: {method}"))


_NOTIFICATION_STATUS = 202
