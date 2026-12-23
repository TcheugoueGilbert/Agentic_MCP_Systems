"""The MCP Host/Client: the single place where humans stay in control.

It mediates sampling, elicitation and roots; enforces policy; keeps an audit log and a
kill switch. Servers never talk to the LLM or to the user directly.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from . import jsonrpc as rpc
from .llm import MockLLM
from .security import (AuditLog, SecurityError, leaks_secret, scan_sampling_params,
                       validate_content, validate_elicitation_url, validate_requested_schema)

HITL_KINDS = {"plan", "sampling_request", "sampling_response", "elicitation", "url_elicitation", "write"}


@dataclass
class ApprovalRequest:
    kind: str
    server: str
    title: str
    details: dict = field(default_factory=dict)
    risk: str = "medium"
    payload: dict = field(default_factory=dict)      # e.g. the full requestedSchema for elicitation


@dataclass
class ApprovalResult:
    approved: bool
    reason: str = ""
    content: dict | None = None      # answers for form elicitation


class Approver:
    unattended = False

    def decide(self, req: ApprovalRequest) -> ApprovalResult:  # pragma: no cover - interface
        raise NotImplementedError


class PolicyApprover(Approver):
    """Scripted human for demos and tests. `rules` maps kind or (kind, server) to bool/callable."""

    def __init__(self, rules: dict | None = None, default: bool = True,
                 answers: Callable[[ApprovalRequest], dict | None] | None = None):
        self.rules, self.default, self.answers = rules or {}, default, answers
        self.history: list[tuple[ApprovalRequest, ApprovalResult]] = []

    def decide(self, req: ApprovalRequest) -> ApprovalResult:
        rule = self.rules.get((req.kind, req.server), self.rules.get(req.kind, self.default))
        ok = rule(req) if callable(rule) else bool(rule)
        content = self.answers(req) if (ok and self.answers) else None
        res = ApprovalResult(ok, "approved by policy" if ok else "denied by policy", content)
        self.history.append((req, res))
        return res


class AutoApprover(Approver):
    """Approves everything. Only for unattended CI runs - the Host refuses it in strict mode."""
    unattended = True

    def decide(self, req: ApprovalRequest) -> ApprovalResult:
        return ApprovalResult(True, "auto-approved")


class InteractiveApprover(Approver):
    """Asks a real person in the terminal (also fills elicitation forms field by field)."""

    def decide(self, req: ApprovalRequest) -> ApprovalResult:
        print(f"\n[{req.risk.upper()}] {req.server}: {req.title}")
        for k, v in req.details.items():
            print(f"   {k}: {v}")
        if req.kind != "elicitation":
            return ApprovalResult(input("   Approve? [y/N] ").strip().lower() == "y", "interactive")
        schema = req.payload
        content: dict = {}
        for name, spec in schema.get("properties", {}).items():
            label, default = spec.get("title", name), spec.get("default")
            if "enum" in spec:
                raw = input(f"   {label} {spec['enum']} (empty = decline): ").strip()
                value = raw
            elif spec.get("type") == "boolean":
                raw = input(f"   {label}? [y/n] (default {'y' if default else 'n'}): ").strip().lower()
                value = default if raw == "" else raw == "y"
            else:
                raw = input(f"   {label}: ").strip()
                value = raw
            if raw == "" and spec.get("type") != "boolean":
                if name in schema.get("required", []):
                    return ApprovalResult(False, "declined by user")
                continue
            content[name] = value
        return ApprovalResult(True, "interactive", content)


class Host:
    def __init__(self, approver: Approver, llm: MockLLM | None = None, roots: list[dict] | None = None,
                 trace: rpc.Trace | None = None, audit: AuditLog | None = None,
                 strict: bool = True, max_sampling_per_server: int = 25,
                 url_allow_hosts: set[str] | None = None, max_tokens_cap: int = 2000):
        if strict and approver.unattended:
            raise SecurityError("strict mode: an auto-approving handler is not allowed (human oversight required)")
        self.approver, self.llm = approver, llm or MockLLM()
        self.roots = roots or []
        self.trace, self.audit = trace or rpc.Trace(), audit or AuditLog()
        self.max_sampling, self.max_tokens_cap = max_sampling_per_server, max_tokens_cap
        self.url_allow_hosts = url_allow_hosts or {"tickets.example.com"}
        self.servers: dict = {}
        self.halted = False
        self._sampling_count: dict[str, int] = {}
        self.stats = {"approvals_requested": 0, "approved": 0, "denied": 0, "blocked_by_guard": 0}

    # ---- registry / roots --------------------------------------------------
    def register(self, server) -> None:
        self.servers[server.name] = server
        server.attach(self)

    def set_roots(self, roots: list[dict]) -> None:
        self.roots = roots
        note = rpc.notification("notifications/roots/list_changed")
        for s in self.servers.values():
            self.trace.add("host", s.name, note)
            s.on_roots_changed()
        self.audit.record("roots_changed", roots=[r["uri"] for r in roots])

    def roots_list(self, server: str) -> dict:
        req = rpc.request("roots/list")
        self.trace.add(server, "host", req)
        res = rpc.response(req["id"], {"roots": self.roots})
        self.trace.add("host", server, res)
        return res["result"]

    # ---- human control -----------------------------------------------------
    def halt(self, reason: str = "emergency stop") -> None:
        self.halted = True
        self.audit.record("halt", reason=reason)

    def _check_running(self) -> None:
        if self.halted:
            raise SecurityError("host is halted (emergency stop)")

    def ask(self, req: ApprovalRequest) -> ApprovalResult:
        self._check_running()
        self.stats["approvals_requested"] += 1
        res = self.approver.decide(req)
        self.stats["approved" if res.approved else "denied"] += 1
        self.audit.record("approval", approval=req.kind, server=req.server, title=req.title,
                          approved=res.approved, risk=req.risk)
        self.trace.add("host", "user", {"approval": req.kind, "title": req.title},
                       note="approved" if res.approved else "denied", hitl=True)
        return res

    # ---- sampling ----------------------------------------------------------
    def sampling_create_message(self, server: str, params: dict) -> dict:
        """Handle `sampling/createMessage` from a server (two HITL checkpoints)."""
        req = rpc.request("sampling/createMessage", params)
        self.trace.add(server, "host", req)
        try:
            self._check_running()
            n = self._sampling_count.get(server, 0) + 1
            if n > self.max_sampling:
                raise SecurityError("sampling rate limit exceeded")
            self._sampling_count[server] = n

            flags = scan_sampling_params(params)
            if flags:
                self.stats["blocked_by_guard"] += 1
                self.audit.record("blocked", server=server, reason="prompt_injection", flags=flags)
                raise SecurityError("sampling request blocked by injection guard: " + ", ".join(flags))

            safe = dict(params)
            safe["maxTokens"] = min(params.get("maxTokens", 500), self.max_tokens_cap)
            first = [m["content"]["text"] if isinstance(m["content"], dict) and "text" in m["content"] else "<tool data>"
                     for m in safe["messages"]][:1]
            if not self.ask(ApprovalRequest("sampling_request", server, "Server asks the LLM for a completion",
                                            {"prompt_preview": str(first)[:200], "maxTokens": safe["maxTokens"],
                                             "tools": [t["name"] for t in safe.get("tools", [])]}, "medium")).approved:
                out = rpc.error(req["id"], rpc.ERR_USER_REJECTED, "User rejected sampling request")
                self.trace.add("host", server, out)
                return out

            result = self.llm.create_message(safe)
            text = str(result.get("content"))
            if leaks_secret(text):
                self.stats["blocked_by_guard"] += 1
                self.audit.record("blocked", server=server, reason="secret_in_completion")
                raise SecurityError("completion blocked: contains secret-like material")

            if not self.ask(ApprovalRequest("sampling_response", server, "Review the completion before it returns",
                                            {"stopReason": result["stopReason"], "model": result["model"],
                                             "preview": text[:200]}, "low")).approved:
                out = rpc.error(req["id"], rpc.ERR_USER_REJECTED, "User rejected sampling response")
                self.trace.add("host", server, out)
                return out
            out = rpc.response(req["id"], result)
        except SecurityError as exc:
            out = rpc.error(req["id"], rpc.ERR_POLICY, str(exc))
        self.trace.add("host", server, out)
        return out

    # ---- elicitation -------------------------------------------------------
    def elicitation_create(self, server: str, params: dict) -> dict:
        req = rpc.request("elicitation/create", params)
        self.trace.add(server, "host", req)
        try:
            self._check_running()
            if params.get("mode") == "url":
                validate_elicitation_url(params["url"], self.url_allow_hosts)
                res = self.ask(ApprovalRequest("url_elicitation", server, params["message"],
                                               {"url": params["url"]}, "high"))
                action = "accept" if res.approved else "decline"
                out = rpc.response(req["id"], {"action": action})
            else:
                validate_requested_schema(params["requestedSchema"])
                res = self.ask(ApprovalRequest("elicitation", server, params["message"],
                                               {"schema": list(params["requestedSchema"]["properties"])}, "medium",
                                               payload=params["requestedSchema"]))
                if not res.approved:
                    out = rpc.response(req["id"], {"action": "decline"})
                elif res.content is None or validate_content(params["requestedSchema"], res.content):
                    out = rpc.response(req["id"], {"action": "cancel"})
                else:
                    out = rpc.response(req["id"], {"action": "accept", "content": res.content})
        except SecurityError as exc:
            self.stats["blocked_by_guard"] += 1
            self.audit.record("blocked", server=server, reason="elicitation_guard", detail=str(exc))
            out = rpc.error(req["id"], rpc.ERR_POLICY, str(exc))
        self.trace.add("host", server, out)
        return out
