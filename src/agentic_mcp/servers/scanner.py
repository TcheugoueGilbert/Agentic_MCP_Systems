"""vuln-scanner agent - static code analysis. Uses: Roots. Delegates: none."""
from __future__ import annotations

import re

from .base import MCPServer

SEVERITY_ORDER = {"critical": 4, "high": 3, "medium": 2, "low": 1}

RULES = [  # id, severity, cwe, regex, message
    ("PY-SQLI", "critical", "CWE-89", r"""\.execute\(\s*(?:f["']|["'].*["']\s*(?:%|\.format\())""",
     "SQL query built with string formatting"),
    ("PY-SECRET", "critical", "CWE-798",
     r"""(?i)(api[_-]?key|secret|password|token)\w*\s*=\s*["'][A-Za-z0-9_\-]{12,}["']""", "Hard-coded credential"),
    ("PY-EVAL", "critical", "CWE-95", r"\beval\(", "eval() on dynamic input"),
    ("PY-PICKLE", "critical", "CWE-502", r"pickle\.loads?\(", "Unsafe deserialisation with pickle"),
    ("PY-SHELL", "critical", "CWE-78", r"shell\s*=\s*True", "Shell command built from input"),
    ("PY-DEBUG", "high", "CWE-489", r"\.run\(.*debug\s*=\s*True", "Debug mode enabled"),
    ("PY-TLS", "high", "CWE-295", r"verify\s*=\s*False", "TLS verification disabled"),
    ("PY-MD5", "medium", "CWE-327", r"hashlib\.(md5|sha1)\(", "Weak hash function"),
]


def redact(line: str) -> str:
    return re.sub(r"""(["'])[A-Za-z0-9_\-]{12,}\1""", '"****"', line)


class ScannerServer(MCPServer):
    name = "vuln-scanner"
    description = "Static analysis of source code for common vulnerability patterns"
    capabilities = ("roots",)

    def __init__(self) -> None:
        super().__init__()
        self.last: list[dict] = []
        self.tool("scan_codebase", "Scan Python files under a root for vulnerabilities",
                  {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                  self.scan_codebase)
        self.resources["scan://findings"] = lambda: self.last

    def scan_codebase(self, path: str) -> dict:
        findings, files = [], self.fs.list_files(path, exts=(".py",))
        for f in files:
            for i, line in enumerate(self.fs.read_text(f).splitlines(), 1):
                for rid, sev, cwe, pat, msg in RULES:
                    if re.search(pat, line):
                        findings.append({"id": f"{rid}:{f.name}:{i}", "category": "code", "rule": rid,
                                         "severity": sev, "cwe": cwe, "file": str(f), "line": i,
                                         "code": line, "snippet": redact(line.strip()), "message": msg})
        self.last = findings
        return {"files_scanned": len(files), "findings": findings}
