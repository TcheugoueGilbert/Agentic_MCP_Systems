"""Deterministic mock LLM that sits behind the Host's sampling handler.

No network and no API key are needed: results are reproducible, which makes the
demo, the tests and the report figures stable. Replace `MockLLM` by a real
provider adapter in production (see the Deployment section of the technical report).
"""
from __future__ import annotations

import json
import re

MODEL_CATALOG = {            # higher = better for that axis (cost: higher = cheaper)
    "mock-haiku": {"cost": 0.9, "speed": 0.9, "intelligence": 0.4},
    "mock-sonnet": {"cost": 0.5, "speed": 0.6, "intelligence": 0.75},
    "mock-opus": {"cost": 0.1, "speed": 0.3, "intelligence": 0.95},
}


def select_model(prefs: dict | None) -> str:
    """MCP model preferences: hints first (substring match), then advisory priorities."""
    prefs = prefs or {}
    for hint in prefs.get("hints", []):
        name = hint.get("name", "")
        for model in MODEL_CATALOG:
            if name and name in model:
                return model
    cp = prefs.get("costPriority", 0.0)
    sp = prefs.get("speedPriority", 0.0)
    ip = prefs.get("intelligencePriority", 0.0)

    def score(m: str) -> float:
        c = MODEL_CATALOG[m]
        return cp * c["cost"] + sp * c["speed"] + ip * c["intelligence"]

    return max(MODEL_CATALOG, key=score)


def _blocks(message: dict) -> list[dict]:
    content = message.get("content")
    if isinstance(content, dict):
        return [content]
    return list(content or [])


def first_text(messages: list[dict]) -> str:
    for m in messages:
        for b in _blocks(m):
            if b.get("type") == "text":
                return b["text"]
    return ""


def _tool_result_text(messages: list[dict]) -> str | None:
    for m in messages:
        for b in _blocks(m):
            if b.get("type") == "tool_result":
                return " ".join(c.get("text", "") for c in b.get("content", []))
    return None


# rule id -> list of (regex, replacement, extra imports, explanation)
PATCH_TEMPLATES = {
    "PY-SQLI": [
        (r"""execute\("(.*?)'%s'(.*?)"\s*%\s*(\w+)\)""", r'execute("\1?\2", (\3,))', [],
         "Use a parameterised query so user input is never concatenated into SQL."),
        (r"""execute\(f"(.*?)'\{(\w+)\}'(.*?)"\)""", r'execute("\1?\3", (\2,))', [],
         "Use a parameterised query so user input is never concatenated into SQL."),
    ],
    "PY-SECRET": [
        (r"""^(\s*)(\w+)\s*=\s*["'][^"']+["']""", r'\1\2 = os.environ["\2"]', ["os"],
         "Read the secret from the environment (or a vault) and rotate the leaked value."),
    ],
    "PY-EVAL": [
        (r"\beval\(", "ast.literal_eval(", ["ast"],
         "literal_eval only accepts Python literals and cannot execute code."),
    ],
    "PY-PICKLE": [
        (r"pickle\.loads\(", "json.loads(", ["json"],
         "Replace pickle (arbitrary code execution) with a data-only format such as JSON."),
    ],
    "PY-SHELL": [
        (r"""subprocess\.(\w+)\("([^"]*?)\s*"\s*\+\s*(\w+),\s*shell=True\)""",
         lambda m: "subprocess.%s(%s, shell=False, check=False)" % (
             m.group(1), json.dumps(m.group(2).split() + ["__ARG__"]).replace('"__ARG__"', m.group(3))),
         [], "Pass an argument list and disable the shell to prevent command injection."),
    ],
}


def _result(model: str, content, stop: str = "endTurn") -> dict:
    return {"role": "assistant", "content": content, "model": model, "stopReason": stop}


class MockLLM:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def create_message(self, params: dict) -> dict:
        model = select_model(params.get("modelPreferences"))
        sp = params.get("systemPrompt", "")
        tag = re.match(r"\[task:(\w+)\]", sp)
        task = tag.group(1) if tag else "chat"
        messages = params["messages"]
        tools = {t["name"] for t in params.get("tools", [])}
        self.calls.append({"model": model, "task": task, "tools": sorted(tools)})

        if task == "patch":
            payload = json.loads(first_text(messages))
            tool_text = _tool_result_text(messages)
            if "lookup_cwe" in tools and tool_text is None:
                return _result(model, [{"type": "tool_use", "id": "call_1", "name": "lookup_cwe",
                                        "input": {"cwe": payload["cwe"]}}], "toolUse")
            return _result(model, {"type": "text", "text": json.dumps(self._patch(payload, tool_text))})
        if task == "summary":
            stats = json.loads(first_text(messages))
            return _result(model, {"type": "text", "text": self._summary(stats)})
        if task == "plan":
            return _result(model, {"type": "text", "text": json.dumps(self._plan(first_text(messages)))})
        return _result(model, {"type": "text", "text": "ok"})

    @staticmethod
    def _patch(payload: dict, cwe_text: str | None) -> dict:
        code = payload["code"]
        for pattern, repl, imports, why in PATCH_TEMPLATES.get(payload["rule"], []):
            if re.search(pattern, code):
                fixed = re.sub(pattern, repl, code, count=1)
                if cwe_text:
                    why = f"{why} ({cwe_text})"
                return {"fixed_line": fixed, "extra_imports": imports, "explanation": why, "confidence": 0.9}
        return {"fixed_line": code, "extra_imports": [], "explanation": "No safe automatic fix; manual review.",
                "confidence": 0.0}

    @staticmethod
    def _summary(s: dict) -> str:
        return (f"The assessment covered {s['files']} files and found {s['total']} issues "
                f"({s['critical']} critical, {s['high']} high). {s['fixed']} critical code or dependency issues "
                f"were fixed after human approval and re-verified; {s['tickets']} tickets track the remainder. "
                f"Infrastructure findings were not auto-fixed by policy and need an owner.")

    @staticmethod
    def _plan(request_text: str) -> list[str]:
        t = request_text.lower()
        steps = ["scan_codebase", "audit_dependencies", "review_infrastructure"]
        if "fix" in t or "patch" in t:
            steps += ["propose_patch", "apply_patch"]
        steps += ["generate_report", "create_tickets"]
        return steps
