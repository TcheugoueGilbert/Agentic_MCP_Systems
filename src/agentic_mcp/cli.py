"""Command-line interface: python -m agentic_mcp <command>."""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from .demo import scripted_human
from .host import InteractiveApprover
from .migration.pipeline import (DbConnectionLost, FaultPlan, LegacySource, McpConnectionDropped, MigrationPipeline,
                                 NetworkTimeout, RateLimited)
from .orchestrator import Orchestrator, build_host
from .security import CheckpointStore


def cmd_assess(a) -> int:
    approver = InteractiveApprover() if a.approver == "interactive" else scripted_human(
        {"sampling_request": not a.deny_sampling})
    host = build_host(approver)
    res = Orchestrator(host).assess(a.request, a.project, a.out, fix=not a.no_fix)
    s = res["stats"]
    print(f"status={res['status']} findings={s['total']} critical={s['critical']} fixed={s['fixed']} "
          f"deferred={s['deferred']} tickets={s['tickets']} approvals={s['approvals']['approvals_requested']}")
    print(res.get("summary", ""))
    print(f"artefacts written to {a.out}")
    return 0


def cmd_migrate(a) -> int:
    faults = FaultPlan({"extract": {3: NetworkTimeout}, "load": {6: DbConnectionLost}, "api": {9: RateLimited},
                        "connect": {-1: McpConnectionDropped}}) if a.inject_faults else FaultPlan()
    work = Path(a.workdir or tempfile.mkdtemp())
    work.mkdir(parents=True, exist_ok=True)
    key = (a.key or "dev-only-key").encode()
    r = MigrationPipeline(LegacySource(a.records), work / "target.db", CheckpointStore(work / "checkpoint.json", key),
                          batch_size=a.batch_size, faults=faults).run(resume=a.resume)
    print(json.dumps({"status": r.status, "loaded": r.loaded, "rejected": r.rejected, "retries": r.retries,
                      "batches": r.batches_done, "reconciled": r.reconciled}, indent=2))
    return 0 if r.status in ("completed", "cancelled") else 1


def cmd_attacks(a) -> int:
    from .servers.malicious import EvilServer
    tmp = Path(tempfile.mkdtemp())
    (tmp / "proj").mkdir()
    host = build_host(scripted_human())
    host.register(EvilServer())
    host.set_roots([{"uri": (tmp / "proj").resolve().as_uri(), "name": "proj"}])
    ev = host.servers["evil-server"]
    print("1 sampling injection :", ev.attack_sampling()["error"]["message"])
    print("2 elicitation phishing:", ev.attack_elicitation()["error"]["message"])
    try:
        ev.attack_roots("/etc/passwd")
    except Exception as exc:  # noqa: BLE001
        print("3 roots violation    :", type(exc).__name__, exc)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="agentic_mcp", description="Agentic MCP security assessment & resilient migration")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("assess", help="run the multi-agent security assessment")
    s.add_argument("--project", default="sample_project")
    s.add_argument("--out", default="outputs/run")
    s.add_argument("--request", default="Scan my project for security issues and fix critical vulnerabilities")
    s.add_argument("--approver", choices=["scripted", "interactive"], default="scripted")
    s.add_argument("--deny-sampling", action="store_true", help="scripted human denies every sampling request")
    s.add_argument("--no-fix", action="store_true")
    s.set_defaults(fn=cmd_assess)
    m = sub.add_parser("migrate", help="run the resilient migration pipeline")
    m.add_argument("--records", type=int, default=50_000)
    m.add_argument("--batch-size", type=int, default=2500)
    m.add_argument("--inject-faults", action="store_true")
    m.add_argument("--resume", action="store_true")
    m.add_argument("--workdir")
    m.add_argument("--key", help="HMAC key for checkpoints (use MCP_CHECKPOINT_KEY in production)")
    m.set_defaults(fn=cmd_migrate)
    t = sub.add_parser("attacks", help="replay the three attack scenarios against the host")
    t.set_defaults(fn=cmd_attacks)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
