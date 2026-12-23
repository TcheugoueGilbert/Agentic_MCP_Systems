"""patch-generator agent. Uses: Sampling (incl. tools), Elicitation, Roots. Delegates to vuln-scanner /
dependency-auditor to verify its own fixes."""
from __future__ import annotations

import json

from .base import MCPServer
from .scanner import redact

CWE_CATALOG = {
    "CWE-89": "CWE-89 SQL Injection: neutralise special elements in SQL commands",
    "CWE-798": "CWE-798 Hard-coded credentials: never embed secrets in source",
    "CWE-95": "CWE-95 Eval injection: do not evaluate untrusted input as code",
    "CWE-502": "CWE-502 Deserialisation of untrusted data",
    "CWE-78": "CWE-78 OS command injection: avoid invoking a shell with user input",
}

LOOKUP_CWE_TOOL = {"name": "lookup_cwe", "description": "Return the title and guidance of a CWE id",
                   "inputSchema": {"type": "object", "properties": {"cwe": {"type": "string"}}, "required": ["cwe"]}}

APPLY_SCHEMA = {"type": "object", "properties": {
    "decision": {"type": "string", "title": "Decision", "enum": ["apply", "skip"]},
    "create_backup": {"type": "boolean", "title": "Keep a .bak backup of the file", "default": True}},
    "required": ["decision"]}


class PatchServer(MCPServer):
    name = "patch-generator"
    description = "Generates and applies security fixes with human confirmation"
    capabilities = ("sampling", "elicitation", "roots", "delegation")

    def __init__(self) -> None:
        super().__init__()
        obj = {"type": "object", "properties": {"finding": {"type": "object"}}, "required": ["finding"]}
        self.tool("propose_patch", "Ask the host LLM (sampling) for a fix", obj, self.propose_patch)
        self.tool("propose_dependency_fix", "Propose a version bump for a vulnerable dependency", obj,
                  self.propose_dependency_fix)
        self.tool("apply_patch", "Apply a proposed patch after user confirmation (elicitation)",
                  {"type": "object", "properties": {"patch": {"type": "object"}}, "required": ["patch"]},
                  self.apply_patch)

    # -- sampling with tools -------------------------------------------------
    def propose_patch(self, finding: dict) -> dict:
        code = redact(finding["code"]) if finding["rule"] == "PY-SECRET" else finding["code"]
        payload = {"rule": finding["rule"], "cwe": finding["cwe"], "file": finding["file"].split("/")[-1],
                   "line": finding["line"], "code": code}
        messages = [{"role": "user", "content": {"type": "text", "text": json.dumps(payload)}}]
        params = {"messages": messages,
                  "systemPrompt": "[task:patch] You are a secure-coding assistant. Reply with JSON only.",
                  "modelPreferences": {"hints": [{"name": "sonnet"}], "costPriority": 0.3,
                                       "speedPriority": 0.2, "intelligencePriority": 0.9},
                  "maxTokens": 400, "includeContext": "none",
                  "tools": [LOOKUP_CWE_TOOL], "toolChoice": {"mode": "auto"}}
        result = self.sample(params)
        for _ in range(3):                                   # server-driven tool loop
            if result["stopReason"] != "toolUse":
                break
            calls = [b for b in result["content"] if b["type"] == "tool_use"]
            messages.append({"role": "assistant", "content": result["content"]})
            messages.append({"role": "user", "content": [
                {"type": "tool_result", "toolUseId": c["id"],
                 "content": [{"type": "text", "text": CWE_CATALOG.get(c["input"]["cwe"], "unknown CWE")}]}
                for c in calls]})
            result = self.sample({**params, "messages": messages})
        data = json.loads(result["content"]["text"])
        return {"rule": finding["rule"], "cwe": finding["cwe"], "file": finding["file"], "line": finding["line"],
                "original": finding["code"], "fixed_line": data["fixed_line"],
                "extra_imports": data["extra_imports"], "explanation": data["explanation"],
                "confidence": data["confidence"], "model": result["model"], "finding_id": finding["id"]}

    def propose_dependency_fix(self, finding: dict) -> dict:
        return {"rule": "DEP-CVE", "cwe": finding["cwe"], "file": finding["file"], "line": finding["line"],
                "original": finding["code"], "fixed_line": f"{finding['package']}=={finding['fixed']}",
                "extra_imports": [], "finding_id": finding["id"],
                "explanation": f"Upgrade {finding['package']} to {finding['fixed']} ({finding['cve']})",
                "confidence": 0.95, "model": "rule-based"}

    # -- elicitation + roots + delegation --------------------------------------
    def apply_patch(self, patch: dict) -> dict:
        if patch["fixed_line"].strip() == patch["original"].strip():
            return {"status": "no_fix", "finding_id": patch["finding_id"]}
        path = patch["file"]
        lines = self.fs.read_text(path).splitlines()
        cands = [i for i, l in enumerate(lines) if l.strip() == patch["original"].strip()]
        if not cands:
            return {"status": "stale", "finding_id": patch["finding_id"]}
        idx = min(cands, key=lambda i: abs(i - (patch["line"] - 1)))
        msg = (f"Apply fix in {path.split('/')[-1]}:{idx + 1}?\n- {patch['original'].strip()}\n"
               f"+ {patch['fixed_line'].strip()}\nWhy: {patch['explanation']}")
        ans = self.elicit(msg, APPLY_SCHEMA)
        if ans["action"] != "accept" or ans["content"].get("decision") != "apply":
            return {"status": "declined", "finding_id": patch["finding_id"]}
        if ans["content"].get("create_backup", True):
            self.fs.write_text(path + ".bak", "\n".join(lines) + "\n")
        indent = lines[idx][: len(lines[idx]) - len(lines[idx].lstrip())]
        new_line = patch["fixed_line"]
        lines[idx] = new_line if new_line.startswith(indent) else indent + new_line.strip()
        for mod in patch["extra_imports"]:
            if f"import {mod}" not in [l.strip() for l in lines]:
                last = max((i for i, l in enumerate(lines[:40]) if l.startswith(("import ", "from "))), default=-1)
                lines.insert(last + 1, f"import {mod}")
        self.fs.write_text(path, "\n".join(lines) + "\n")
        root = str(self.get_roots()[0]["uri"]).replace("file://", "")
        if patch["rule"] == "DEP-CVE":
            found = self.delegate("dependency-auditor", "audit_dependencies", {"path": root})["findings"]
            verified = all(f["id"] != patch["finding_id"] for f in found)
        else:
            found = self.delegate("vuln-scanner", "scan_codebase", {"path": root})["findings"]
            verified = all(not (f["rule"] == patch["rule"] and f["file"] == path and f["code"].strip() == new_line.strip())
                           for f in found)
        return {"status": "applied", "verified": verified, "finding_id": patch["finding_id"]}
