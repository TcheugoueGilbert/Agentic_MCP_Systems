"""Hybrid orchestration: a host-side planner delegates to specialist servers, and the
specialists themselves use Sampling for local intelligence."""
from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

from . import jsonrpc as rpc
from .host import ApprovalRequest, Host
from .security import SecurityError
from .servers.dependencies import DependencyServer
from .servers.infra import InfraServer
from .servers.patcher import PatchServer
from .servers.reporting import ReportingServer
from .servers.scanner import SEVERITY_ORDER, ScannerServer


class ToolError(Exception):
    def __init__(self, msg: str, denied: bool = False):
        super().__init__(msg)
        self.denied = denied


def build_host(approver, **kw) -> Host:
    host = Host(approver, **kw)
    for s in (ScannerServer(), DependencyServer(), InfraServer(), PatchServer(), ReportingServer()):
        host.register(s)
    return host


class Orchestrator:
    MAX_AUTO_FIXES = 10

    def __init__(self, host: Host):
        self.host = host
        self.errors: list[dict] = []

    def call(self, server: str, tool: str, args: dict, retries: int = 1) -> dict:
        last = None
        for attempt in range(retries + 1):
            if self.host.halted:
                raise SecurityError("emergency stop: workflow halted by the user")
            req = rpc.request("tools/call", {"name": tool, "arguments": args})
            res = self.host.servers[server].handle(req, src="orchestrator")
            result = res.get("result", {})
            if not result.get("isError"):
                return result["structuredContent"]
            msg = result["structuredContent"]["error"]
            if self.host.halted:
                raise SecurityError("emergency stop: workflow halted by the user")
            denied = "rejected" in msg or "blocked" in msg or "declined" in msg
            last = ToolError(msg, denied)
            if denied:
                break
            self.host.audit.record("retry", server=server, tool=tool, attempt=attempt + 1, error=msg)
        self.errors.append({"server": server, "tool": tool, "error": str(last)})
        raise last

    # ------------------------------------------------------------------
    def assess(self, request_text: str, project: str, out_dir: str, fix: bool = True) -> dict:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        work = out / "workspace"
        if work.exists():
            shutil.rmtree(work)
        shutil.copytree(project, work)               # never touch the original project
        res = {"request": request_text, "status": "completed", "outcomes": [], "findings": []}
        h = self.host
        h.trace.add("user", "host", {"request": request_text})
        try:
            plan = json.loads(h.llm.create_message({"messages": [{"role": "user", "content": {"type": "text", "text": request_text}}],
                                                    "systemPrompt": "[task:plan]"})["content"]["text"])
            if not h.ask(ApprovalRequest("plan", "orchestrator", "Authorise this plan and scope",
                                         {"steps": plan, "scope": str(work), "writes": "workspace copy only"}, "high")).approved:
                res["status"] = "not_authorised"
                return self._finish(res, out)
            h.set_roots([{"uri": work.resolve().as_uri(), "name": "project"}])
            root = str(work.resolve())

            code = self._safe(res, "vuln-scanner", "scan_codebase", {"path": root})
            deps = self._safe(res, "dependency-auditor", "audit_dependencies", {"path": root})
            infra = self._safe(res, "infra-reviewer", "review_infrastructure", {"path": root})
            findings = sum((x["findings"] for x in (code, deps, infra) if x), [])
            findings.sort(key=lambda f: (-SEVERITY_ORDER[f["severity"]], f["category"], f["file"], f["line"]))
            res["findings"] = findings
            res["files"] = sum(x["files_scanned"] for x in (code, deps, infra) if x)

            if fix:
                targets = [f for f in findings if f["severity"] == "critical" and f["category"] in ("code", "dependency")]
                for f in targets[: self.MAX_AUTO_FIXES]:
                    res["outcomes"].append(self._remediate(f))
            fixed_ids = {o["finding_id"] for o in res["outcomes"] if o["status"] == "applied"}
            after = [f for f in findings if f["id"] not in fixed_ids]
            res["residual"] = after

            tick = self._safe(res, "reporting-ticketing", "create_tickets", {"findings": after}) if after else None
            res["tickets"] = tick["tickets"] if tick else []
            stats = self._stats(res, fixed_ids)
            rep = self._safe(res, "reporting-ticketing", "generate_report", {"stats": stats})
            res["summary"] = rep["summary"] if rep else "Report generation failed - see audit log."
        except SecurityError as exc:
            res["status"] = "halted"
            res["halt_reason"] = str(exc)
            res.setdefault("residual", res["findings"])
        res["stats"] = self._stats(res, {o["finding_id"] for o in res["outcomes"] if o["status"] == "applied"})
        res["stats"]["tickets"] = len(res.get("tickets", []))
        return self._finish(res, out)

    def _safe(self, res, server, tool, args):
        try:
            return self.call(server, tool, args)
        except ToolError as exc:
            res.setdefault("degraded", []).append({"server": server, "tool": tool, "error": str(exc)})
            return None

    def _remediate(self, f: dict) -> dict:
        try:
            if f["category"] == "dependency":
                patch = self.call("patch-generator", "propose_dependency_fix", {"finding": f})
            else:
                patch = self.call("patch-generator", "propose_patch", {"finding": f})
            out = self.call("patch-generator", "apply_patch", {"patch": patch})
            out["rule"] = f["rule"]
            return out
        except ToolError as exc:           # denial or guard block: defer to a human, keep going
            status = "deferred"
            self.host.audit.record("deferred", finding=f["id"], reason=str(exc))
            return {"status": status, "finding_id": f["id"], "rule": f["rule"], "reason": str(exc)}

    def _stats(self, res, fixed_ids) -> dict:
        fs = res["findings"]
        sev = Counter(f["severity"] for f in fs)
        return {"files": res.get("files", 0), "total": len(fs), "critical": sev["critical"], "high": sev["high"],
                "medium": sev["medium"], "low": sev["low"], "fixed": len(fixed_ids),
                "deferred": sum(1 for o in res["outcomes"] if o["status"] in ("deferred", "declined", "stale", "no_fix")),
                "tickets": len(res.get("tickets", [])),
                "by_category": dict(Counter(f["category"] for f in fs)),
                "by_severity": {k: sev[k] for k in ("critical", "high", "medium", "low")},
                "approvals": dict(self.host.stats),
                "messages": len(self.host.trace.events),
                "methods": dict(Counter(e["message"].get("method", "response") for e in self.host.trace.events))}

    def _finish(self, res, out: Path) -> dict:
        (out / "trace.json").write_text(self.host.trace.to_json())
        self.host.audit.dump(out / "audit.jsonl")
        slim = {k: v for k, v in res.items()}
        (out / "result.json").write_text(json.dumps(slim, indent=2, default=str))
        return res
