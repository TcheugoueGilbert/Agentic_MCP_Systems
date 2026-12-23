"""reporting-ticketing agent. Uses: Sampling (summary) and Elicitation (form + URL mode)."""
from __future__ import annotations

import json

from .base import MCPServer

TICKET_SCHEMA = {"type": "object", "properties": {
    "project_key": {"type": "string", "title": "Ticket project key", "description": "e.g. SEC"},
    "min_severity": {"type": "string", "title": "Minimum severity", "enum": ["critical", "high", "medium"]},
    "assignee_team": {"type": "string", "title": "Owning team"},
    "notify_channel": {"type": "string", "title": "Notification channel", "enum": ["#security", "#devops", "none"]},
    "include_snippets": {"type": "boolean", "title": "Include code snippets in tickets", "default": False}},
    "required": ["project_key", "min_severity"]}

SEV = {"critical": 4, "high": 3, "medium": 2, "low": 1}


class ReportingServer(MCPServer):
    name = "reporting-ticketing"
    description = "Writes the executive summary and creates tickets / notifications"
    capabilities = ("sampling", "elicitation")

    def __init__(self) -> None:
        super().__init__()
        self.authorised = False
        self.tickets: list[dict] = []
        self.tool("generate_report", "Summarise the assessment with the host LLM (sampling)",
                  {"type": "object", "properties": {"stats": {"type": "object"}}, "required": ["stats"]},
                  self.generate_report)
        self.tool("create_tickets", "Create tickets after user confirmation (elicitation)",
                  {"type": "object", "properties": {"findings": {"type": "array"}}, "required": ["findings"]},
                  self.create_tickets)

    def generate_report(self, stats: dict) -> dict:
        res = self.sample({"messages": [{"role": "user", "content": {"type": "text", "text": json.dumps(stats)}}],
                           "systemPrompt": "[task:summary] Write a concise executive summary.",
                           "modelPreferences": {"costPriority": 0.8, "speedPriority": 0.6, "intelligencePriority": 0.3},
                           "maxTokens": 300})
        return {"summary": res["content"]["text"], "model": res["model"]}

    def create_tickets(self, findings: list) -> dict:
        if not self.authorised:                      # credentials never travel through MCP: URL mode
            ans = self.elicit_url("Authorise the ticketing system (opens your browser)",
                                  "https://tickets.example.com/oauth/authorize?client=mcp-security", "elic-oauth-1")
            if ans["action"] != "accept":
                return {"status": "not_authorised", "tickets": []}
            self.authorised = True
        ans = self.elicit(f"{len(findings)} findings are not fixed. Create tickets?", TICKET_SCHEMA)
        if ans["action"] != "accept":
            return {"status": "declined", "tickets": []}
        c = ans["content"]
        keep = [f for f in findings if SEV[f["severity"]] >= SEV[c["min_severity"]]]
        for f in keep:
            t = {"key": f"{c['project_key']}-{len(self.tickets) + 1}", "title": f"[{f['severity'].upper()}] {f['message']}",
                 "severity": f["severity"], "finding_id": f["id"], "team": c.get("assignee_team", "unassigned")}
            if c.get("include_snippets"):
                t["snippet"] = f["snippet"]
            self.tickets.append(t)
        return {"status": "created", "tickets": self.tickets, "notify": c.get("notify_channel", "none")}
