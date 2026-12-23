"""Base class for MCP server agents. Capabilities used: Sampling, Elicitation, Roots, delegation."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .. import jsonrpc as rpc
from ..security import BoundaryViolation, RootsGuard, SecurityError

SKIP_DIRS = {".git", "venv", ".venv", "node_modules", "__pycache__", ".bak"}


class GuardedFS:
    """All file access goes through the roots granted by the client (checked on real paths)."""

    def __init__(self, server: "MCPServer"):
        self.server = server

    def _guard(self) -> RootsGuard:
        return RootsGuard(self.server.get_roots())

    def list_files(self, root: str, names: tuple = (), exts: tuple = ()) -> list[Path]:
        base = self._guard().check(root)
        out = []
        for dirpath, dirnames, files in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for f in sorted(files):
                p = Path(dirpath) / f
                if (names and f in names) or (exts and p.suffix in exts) or (not names and not exts):
                    out.append(self._guard().check(p))
        return sorted(out)

    def read_text(self, path: str | Path) -> str:
        return self._guard().check(path).read_text()

    def write_text(self, path: str | Path, text: str) -> None:
        self._guard().check(path).write_text(text)


class MCPServer:
    name = "base"
    description = ""
    capabilities: tuple = ()

    def __init__(self) -> None:
        self.host = None
        self.tools: dict[str, dict] = {}
        self.resources: dict[str, callable] = {}
        self._roots: list[dict] | None = None
        self.fs = GuardedFS(self)

    # ---- wiring --------------------------------------------------------
    def attach(self, host) -> None:
        self.host = host

    def on_roots_changed(self) -> None:
        self._roots = None            # force a fresh roots/list

    def get_roots(self) -> list[dict]:
        if self._roots is None:
            self._roots = self.host.roots_list(self.name)["roots"]
        return self._roots

    def tool(self, name: str, description: str, schema: dict, fn) -> None:
        self.tools[name] = {"name": name, "description": description, "inputSchema": schema, "fn": fn}

    # ---- capabilities --------------------------------------------------
    def sample(self, params: dict) -> dict:
        resp = self.host.sampling_create_message(self.name, params)
        if "error" in resp:
            raise PermissionError(resp["error"]["message"])
        return resp["result"]

    def elicit(self, message: str, schema: dict) -> dict:
        resp = self.host.elicitation_create(self.name, {"message": message, "requestedSchema": schema})
        if "error" in resp:
            raise PermissionError(resp["error"]["message"])
        return resp["result"]

    def elicit_url(self, message: str, url: str, elicitation_id: str) -> dict:
        resp = self.host.elicitation_create(self.name, {"mode": "url", "message": message, "url": url,
                                                        "elicitationId": elicitation_id})
        if "error" in resp:
            raise PermissionError(resp["error"]["message"])
        return resp["result"]

    def delegate(self, agent: str, tool: str, arguments: dict) -> dict:
        """Server-to-server delegation, always mediated (and logged) by the host."""
        target = self.host.servers[agent]
        req = rpc.request("tools/call", {"name": tool, "arguments": arguments})
        self.host.trace.add(self.name, "host", req, note=f"delegate -> {agent}")
        self.host.audit.record("delegation", src=self.name, dst=agent, tool=tool)
        return target.handle(req, src="host")["result"]["structuredContent"]

    # ---- JSON-RPC entry point -------------------------------------------
    def handle(self, request: dict, src: str = "host") -> dict:
        self.host.trace.add(src, self.name, request)
        method, params, rid = request["method"], request.get("params", {}), request["id"]
        try:
            if method == "initialize":
                result = {"protocolVersion": "2025-11-25", "serverInfo": {"name": self.name},
                          "capabilities": {"tools": {}, "resources": {}}}
            elif method == "tools/list":
                result = {"tools": [{k: v for k, v in t.items() if k != "fn"} for t in self.tools.values()]}
            elif method == "tools/call":
                data = self.tools[params["name"]]["fn"](**params.get("arguments", {}))
                result = {"content": [{"type": "text", "text": json.dumps(data)[:4000]}],
                          "structuredContent": data, "isError": False}
            elif method == "resources/list":
                result = {"resources": [{"uri": u, "name": u} for u in self.resources]}
            elif method == "resources/read":
                result = {"contents": [{"uri": params["uri"], "mimeType": "application/json",
                                        "text": json.dumps(self.resources[params["uri"]]())}]}
            else:
                out = rpc.error(rid, rpc.ERR_METHOD_NOT_FOUND, f"unknown method {method}")
                self.host.trace.add(self.name, src, out)
                return out
            out = rpc.response(rid, result)
        except (PermissionError, KeyError, ValueError, SecurityError) as exc:
            if isinstance(exc, BoundaryViolation):
                self.host.audit.record("blocked", server=self.name, reason="boundary_violation", detail=str(exc))
                self.host.stats["blocked_by_guard"] += 1
            out = rpc.response(rid, {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                                     "isError": True, "structuredContent": {"error": str(exc)}})
        self.host.trace.add(self.name, src, out)
        return out
