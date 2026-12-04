"""The MCP endpoint: JSON-RPC 2.0 over HTTP POST.

The transport is the request/response half of streamable HTTP: one JSON-RPC
message per POST, answered with ``application/json``. A tool that is not enabled
is a JSON-RPC error like any other unknown method, so a caller cannot tell a
disabled tool from a missing one. A tool that runs and fails is a result with
``isError``, not a protocol error: the model reads the provider's refusal and
can choose another action.
"""

from __future__ import annotations

import json

from . import tools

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


def handle(payload, registry=None):
    """Answer one POST body: ``(http status, response body or None)``."""
    try:
        message = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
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
        listed = [] if registry is None else registry.listed()
        return 200, _dumps(_result(request_id, {"tools": listed}))
    if method == "tools/call":
        return _call_tool(request_id, message.get("params"), registry)
    return 200, _dumps(_error(request_id, METHOD_NOT_FOUND, f"unknown method: {method}"))


def _call_tool(request_id, params, registry):
    if not isinstance(params, dict) or not isinstance(params.get("name"), str):
        return 200, _dumps(_error(request_id, INVALID_PARAMS, "tools/call needs a tool name"))
    name = params["name"]
    arguments = params.get("arguments") or {}
    if not isinstance(arguments, dict):
        return 200, _dumps(_error(request_id, INVALID_PARAMS, "arguments must be an object"))
    try:
        if registry is None:
            raise tools.UnknownTool(name)
        text = registry.call(name, arguments)
    except tools.UnknownTool:
        return 200, _dumps(_error(request_id, INVALID_PARAMS, f"unknown tool: {name}"))
    except (
        tools.ToolError,
        tools.CalDAVError,
        tools.ImmichError,
        tools.MailError,
        tools.SieveError,
    ) as exc:
        return 200, _dumps(_result(request_id, _tool_result(str(exc), is_error=True)))
    return 200, _dumps(_result(request_id, _tool_result(text)))


def _tool_result(text, is_error=False):
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


_NOTIFICATION_STATUS = 202
