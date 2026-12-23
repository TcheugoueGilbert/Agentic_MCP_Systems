"""dependency-auditor agent - known CVEs. Uses: Roots. Delegates: none.

The bundled CVE table is a small *curated offline sample* for demonstration. In production
query OSV / NVD (see the deployment section of the report) instead of this file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .base import MCPServer

DB_PATH = Path(__file__).resolve().parents[3] / "data" / "cve_db.json"


def vt(version: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", version))


class DependencyServer(MCPServer):
    name = "dependency-auditor"
    description = "Checks pinned dependencies against a CVE database"
    capabilities = ("roots",)

    def __init__(self, db_path: Path = DB_PATH) -> None:
        super().__init__()
        self.db = json.loads(Path(db_path).read_text())
        self.tool("audit_dependencies", "Audit requirements*.txt under a root",
                  {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
                  self.audit_dependencies)
        self.resources["cve://database"] = lambda: self.db

    def audit_dependencies(self, path: str) -> dict:
        findings, files = [], self.fs.list_files(path, names=("requirements.txt",))
        for f in files:
            for i, line in enumerate(self.fs.read_text(f).splitlines(), 1):
                m = re.match(r"^\s*([A-Za-z0-9_.\-]+)==([\w.]+)", line)
                if not m:
                    continue
                pkg, ver = m.group(1).lower(), m.group(2)
                for e in self.db:
                    if e["package"].lower() == pkg and vt(ver) < vt(e["fixed"]):
                        findings.append({"id": f"{e['cve']}:{pkg}", "category": "dependency", "rule": "DEP-CVE",
                                         "severity": e["severity"], "cwe": e.get("cwe", ""), "file": str(f),
                                         "line": i, "code": line, "snippet": line.strip(), "package": pkg,
                                         "installed": ver, "fixed": e["fixed"], "cve": e["cve"],
                                         "message": f"{pkg} {ver} is affected by {e['cve']}: {e['summary']}"})
        return {"files_scanned": len(files), "findings": findings}
