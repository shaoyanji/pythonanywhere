"""Stateless MCP server: JSON-RPC 2.0 over Streamable HTTP, plain POST, no SSE.

Disabled (404 for every method) unless MCP_TOKEN is set. Batches are rejected
with -32600. CSRF does not apply: callers authenticate with a bearer token.
"""

from __future__ import annotations

import hmac
import json

from flask import Blueprint, Response, current_app, jsonify, request

from app.services.resume import mcp_tools

mcp_bp = Blueprint("mcp", __name__)

MAX_BODY_BYTES = 256 * 1024
SUPPORTED_VERSIONS = ("2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "pythonanywhere-resume-mcp", "version": "1.0.0"}


def _token_ok(expected: str) -> bool:
    header = request.headers.get("Authorization", "")
    supplied = header[7:].strip() if header[:7].lower() == "bearer " else ""
    supplied = supplied or request.headers.get("X-Fleet-Token", "").strip()
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def _result(request_id, result) -> Response:
    return jsonify({"jsonrpc": "2.0", "id": request_id, "result": result})


def _error(request_id, code: int, message: str) -> Response:
    return jsonify({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


@mcp_bp.route("", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], strict_slashes=False)
def endpoint():
    expected = current_app.config.get("MCP_TOKEN")
    if not expected:
        return jsonify({"error": "not found"}), 404
    if request.method != "POST":
        return jsonify({"error": "method not allowed"}), 405, {"Allow": "POST"}
    if not _token_ok(expected):
        return jsonify({"error": "unauthorized"}), 401, {"WWW-Authenticate": "Bearer"}

    if (request.content_length or 0) > MAX_BODY_BYTES:
        return jsonify({"error": "request too large"}), 413
    raw = request.get_data(cache=False)
    if len(raw) > MAX_BODY_BYTES:
        return jsonify({"error": "request too large"}), 413

    try:
        message = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        return _error(None, -32700, "parse error")
    if not isinstance(message, dict):
        return _error(None, -32600, "invalid request: batches are not supported")

    method = message.get("method")
    if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
        return _error(message.get("id"), -32600, "invalid request")
    if "id" not in message:
        return Response(status=202)

    request_id = message["id"]
    params = message.get("params") or {}
    if not isinstance(params, dict):
        return _error(request_id, -32602, "params must be an object")

    if method == "initialize":
        requested = params.get("protocolVersion")
        version = requested if requested in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[-1]
        return _result(
            request_id,
            {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": mcp_tools.list_tools()})
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or name not in mcp_tools.TOOLS or not isinstance(arguments, dict):
            return _error(request_id, -32602, "unknown tool or invalid arguments")
        try:
            return _result(request_id, mcp_tools.call_tool(name, arguments))
        except mcp_tools.InvalidParams as error:
            return _error(request_id, -32602, str(error))
    return _error(request_id, -32601, f"method not found: {method}")
