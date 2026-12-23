"""Minimal JSON-RPC 2.0 helpers and a message trace used by every component."""
from __future__ import annotations

import itertools
import json
from typing import Any

JSONRPC = "2.0"
ERR_USER_REJECTED = -1          # used by MCP examples for "user rejected sampling"
ERR_METHOD_NOT_FOUND = -32601
ERR_INVALID_PARAMS = -32602
ERR_INTERNAL = -32603
ERR_POLICY = -32001             # project-specific: blocked by host security policy

_ids = itertools.count(1)


def request(method: str, params: dict | None = None, id: Any = None) -> dict:
    msg = {"jsonrpc": JSONRPC, "id": id if id is not None else next(_ids), "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def notification(method: str, params: dict | None = None) -> dict:
    msg = {"jsonrpc": JSONRPC, "method": method}
    if params is not None:
        msg["params"] = params
    return msg


def response(id: Any, result: Any) -> dict:
    return {"jsonrpc": JSONRPC, "id": id, "result": result}


def error(id: Any, code: int, message: str, data: Any = None) -> dict:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return {"jsonrpc": JSONRPC, "id": id, "error": err}


class Trace:
    """Ordered log of every JSON-RPC message exchanged (used for reports and diagrams)."""

    def __init__(self) -> None:
        self.events: list[dict] = []

    def add(self, src: str, dst: str, message: dict, note: str | None = None, hitl: bool = False) -> None:
        self.events.append({"seq": len(self.events) + 1, "from": src, "to": dst,
                            "message": message, "note": note, "hitl": hitl})

    def find(self, method: str) -> list[dict]:
        return [e for e in self.events if e["message"].get("method") == method]

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.events, indent=indent, default=str)
