"""infra-reviewer agent - misconfiguration review. Uses: Roots. Delegates: none."""
from __future__ import annotations

import re

from .base import MCPServer

CHECKS = {
    "Dockerfile": [
        ("INF-DOCKER-LATEST", "medium", r"^\s*FROM\s+\S+:latest", "Unpinned base image tag (:latest)"),
        ("INF-DOCKER-SECRET", "high", r"^\s*ENV\s+\w*(PASSWORD|SECRET|TOKEN|KEY)\w*[= ]\S+", "Secret baked into image"),
    ],
    "compose": [
        ("INF-COMPOSE-PRIV", "high", r"privileged:\s*true", "Container runs privileged"),
        ("INF-COMPOSE-HOSTNET", "medium", r"network_mode:\s*[\"']?host", "Host networking enabled"),
    ],
    "terraform": [
        ("INF-TF-OPENSSH", "critical", r"cidr_blocks\s*=\s*\[\"0\.0\.0\.0/0\"\]", "Ingress open to the whole internet"),
        ("INF-TF-PUBLICS3", "critical", r"acl\s*=\s*\"public-read", "Public S3 bucket ACL"),
        ("INF-TF-NOENC", "high", r"encrypted\s*=\s*false", "Storage encryption disabled"),
    ],
}


class InfraServer(MCPServer):
    name = "infra-reviewer"
    description = "Reviews Dockerfile, docker-compose and Terraform for misconfigurations"
    capabilities = ("roots",)

    def __init__(self) -> None:
        super().__init__()
        self.tool("review_infrastructure", "Review infrastructure files under a root",
                  {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                  self.review_infrastructure)

    @staticmethod
    def _kind(name: str) -> str | None:
        if name == "Dockerfile":
            return "Dockerfile"
        if name.startswith("docker-compose") and name.endswith((".yml", ".yaml")):
            return "compose"
        if name.endswith(".tf"):
            return "terraform"
        return None

    def review_infrastructure(self, path: str) -> dict:
        findings, scanned = [], 0
        for f in self.fs.list_files(path):
            kind = self._kind(f.name)
            if not kind:
                continue
            scanned += 1
            for i, line in enumerate(self.fs.read_text(f).splitlines(), 1):
                for rid, sev, pat, msg in CHECKS[kind]:
                    if re.search(pat, line, re.I):
                        snippet = re.sub(r"(=)\S+$", r"=****", line.strip()) if "SECRET" in rid else line.strip()
                        findings.append({"id": f"{rid}:{f.name}:{i}", "category": "infrastructure", "rule": rid,
                                         "severity": sev, "cwe": "CWE-16", "file": str(f), "line": i,
                                         "code": line, "snippet": snippet, "message": msg})
        return {"files_scanned": scanned, "findings": findings}
