"""Helpers that script the human for demos, tests and the CLI."""
from __future__ import annotations

from .host import ApprovalRequest, PolicyApprover


def demo_answers(req: ApprovalRequest) -> dict | None:
    fields = req.details.get("schema", [])
    if "decision" in fields:
        return {"decision": "apply", "create_backup": True}
    if "project_key" in fields:
        return {"project_key": "SEC", "min_severity": "high", "assignee_team": "AppSec",
                "notify_channel": "#security", "include_snippets": False}
    return None


def scripted_human(rules: dict | None = None) -> PolicyApprover:
    return PolicyApprover(rules=rules or {}, default=True, answers=demo_answers)
