"""Runs every scenario for real and writes diagrams, charts, dashboard and JSON appendix files."""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentic_mcp import dashboard, diagrams  # noqa: E402
from agentic_mcp.demo import scripted_human  # noqa: E402
from agentic_mcp.migration.pipeline import (CancelToken, DbConnectionLost, FaultPlan, LegacySource,  # noqa: E402
                                            McpConnectionDropped, MigrationPipeline, NetworkTimeout, RateLimited)
from agentic_mcp.migration.tasks import TaskManager  # noqa: E402
from agentic_mcp.orchestrator import Orchestrator, build_host  # noqa: E402
from agentic_mcp.security import CheckpointStore  # noqa: E402
from agentic_mcp.servers.malicious import EvilServer  # noqa: E402

OUT, JX, DG = ROOT / "outputs", ROOT / "json_examples", ROOT / "diagrams"
REQ = "Scan my project for security issues and fix critical vulnerabilities"


def dump(path, obj):
    path.write_text(json.dumps(obj, indent=2, default=str))


def main():
    for d in (OUT, JX, DG):
        d.mkdir(exist_ok=True)

    # 1. assessment ----------------------------------------------------------------
    host = build_host(scripted_human())
    res = Orchestrator(host).assess(REQ, str(ROOT / "sample_project"), str(OUT / "assessment"))
    ev = host.trace.events

    def first(method, nth=0, frm=None):
        c = [e for e in ev if e["message"].get("method") == method and (frm is None or e["from"] == frm)]
        return c[nth]

    def reply_to(e):
        return next(x for x in ev if x["message"].get("id") == e["message"]["id"] and "method" not in x["message"])

    # sampling examples: first patch request (with tools) -> toolUse -> follow-up -> final
    s1 = first("sampling/createMessage", 0, "patch-generator")
    s2 = first("sampling/createMessage", 1, "patch-generator")
    s3 = first("sampling/createMessage", 0, "reporting-ticketing")
    dump(JX / "sampling_requests.json", {
        "description": "Real sampling traffic captured from the run (patch-generator uses sampling WITH tools)",
        "request_1_with_tools": s1["message"], "response_1_toolUse": reply_to(s1)["message"],
        "request_2_with_tool_result": s2["message"], "response_2_final": reply_to(s2)["message"],
        "request_summary_cost_priority": s3["message"], "response_summary": reply_to(s3)["message"]})
    el_form = first("elicitation/create", 0, "patch-generator")
    el_tk = [e for e in ev if e["message"].get("method") == "elicitation/create" and "project_key" in
             json.dumps(e["message"]["params"])][0]
    el_url = [e for e in ev if e["message"].get("params", {}).get("mode") == "url"][0]
    dump(JX / "elicitation_schema.json", {
        "description": "Form-mode elicitation with a multi-field schema, URL-mode elicitation, and the host's answers",
        "ticket_request": el_tk["message"], "ticket_response": reply_to(el_tk)["message"],
        "apply_patch_request": el_form["message"], "apply_patch_response": reply_to(el_form)["message"],
        "url_mode_request": el_url["message"], "url_mode_response": reply_to(el_url)["message"]})
    roots = first("roots/list", 0)
    dump(JX / "roots_example.json", {"request": roots["message"], "response": reply_to(roots)["message"],
                                     "list_changed": first("notifications/roots/list_changed")["message"]})
    dump(JX / "agent_tools.json", {n: [{k: v for k, v in t.items() if k != "fn"} for t in s.tools.values()]
                                   for n, s in host.servers.items()})
    dump(OUT / "agent_capabilities.json", {n: list(s.capabilities) for n, s in host.servers.items()})

    # 2. security scenarios ---------------------------------------------------------
    sc = {}
    tmp = Path(tempfile.mkdtemp())
    (tmp / "proj").mkdir()
    (tmp / "ssh").mkdir()
    (tmp / "ssh" / "id_rsa").write_text("PRIVATE")
    h2 = build_host(scripted_human())
    h2.register(EvilServer())
    h2.set_roots([{"uri": (tmp / "proj").resolve().as_uri(), "name": "proj"}])
    ev_s = h2.servers["evil-server"]
    sc["1_malicious_sampling"] = ev_s.attack_sampling()["error"]["message"]
    sc["2_elicitation_phishing"] = ev_s.attack_elicitation()["error"]["message"]
    try:
        ev_s.attack_roots(str(tmp / "ssh" / "id_rsa"))
        sc["3_roots_violation"] = "NOT BLOCKED"
    except Exception as exc:  # noqa: BLE001
        sc["3_roots_violation"] = f"{type(exc).__name__}: blocked"
    dump(OUT / "security_scenarios.json", sc)

    # 3. migration with injected failures -----------------------------------------------
    work = Path(tempfile.mkdtemp())
    N = 50_000
    faults = FaultPlan({"extract": {3: NetworkTimeout, 14: NetworkTimeout}, "load": {6: DbConnectionLost},
                        "api": {9: RateLimited}, "connect": {-1: McpConnectionDropped}})
    mig = MigrationPipeline(LegacySource(N), work / "new.db", CheckpointStore(work / "ck.json", b"demo-key"),
                            batch_size=2500, faults=faults).run()
    dump(OUT / "migration_result.json", {k: v for k, v in mig.__dict__.items()})
    ck = json.loads((work / "ck.json").read_text())
    dump(JX / "checkpoint_structure.json", {
        "description": "On-disk checkpoint envelope: signed body + HMAC-SHA256 (key stored outside the file)",
        "file": {"body": ck["body"], "hmac": ck["hmac"]}, "body_decoded": json.loads(ck["body"])})

    # cancel + resume
    w2 = Path(tempfile.mkdtemp())
    tok, seen = CancelToken(), []
    p1 = MigrationPipeline(LegacySource(N), w2 / "n.db", CheckpointStore(w2 / "c.json", b"k"), batch_size=2500,
                           cancel=tok, progress=lambda p: (seen.append(p), tok.cancel() if len(seen) == 5 else None))
    r1 = p1.run()
    r2 = MigrationPipeline(LegacySource(N), w2 / "n.db", CheckpointStore(w2 / "c.json", b"k"), batch_size=2500).run(resume=True)
    dump(OUT / "migration_cancel_resume.json", {"cancelled": {"status": r1.status, "loaded": r1.loaded, "batches": r1.batches_done},
                                                "resumed": {"status": r2.status, "loaded": r2.loaded, "rejected": r2.rejected,
                                                            "reconciled": r2.reconciled}})

    # async tasks messages
    tm = TaskManager()
    w3 = Path(tempfile.mkdtemp())
    t = tm.create(lambda prog, tk: MigrationPipeline(LegacySource(20_000), w3 / "a.db", CheckpointStore(w3 / "a.json", b"k"),
                  batch_size=2500, progress=prog, cancel=tk, faults=FaultPlan({"extract": {2: NetworkTimeout}})))
    tm.get(t["taskId"])
    tm.result(t["taskId"])
    tm.get(t["taskId"])
    big = tm.create(lambda prog, tk: MigrationPipeline(LegacySource(5_000_000), w3 / "b.db", CheckpointStore(w3 / "b.json", b"k"),
                    batch_size=2500, progress=prog, cancel=tk))
    tm.cancel(big["taskId"])
    tm.result(big["taskId"])
    dump(JX / "async_tasks.json", {"description": "Task-augmented tools/call, tasks/get, tasks/result, tasks/cancel and notifications",
                                   "messages": tm.messages, "notifications": tm.notifications[-4:], "list": tm.list()})

    # 4. benchmark (measured) --------------------------------------------------------------
    bench = []
    for bs in (500, 1000, 2500, 5000, 10000):
        d = Path(tempfile.mkdtemp())
        t0 = time.perf_counter()
        r = MigrationPipeline(LegacySource(30_000), d / "b.db", CheckpointStore(d / "c.json", b"k"), batch_size=bs).run()
        bench.append((bs, r.extracted / (time.perf_counter() - t0)))
    dump(OUT / "benchmark.json", bench)

    # 5. figures -----------------------------------------------------------------------------
    diagrams.build_all(DG)
    paths = dashboard.build_charts(res, mig, bench, OUT / "charts")
    dashboard.build_html(res, mig, paths, OUT / "dashboard.html")
    print("assessment:", res["stats"]["total"], "findings,", res["stats"]["fixed"], "fixed")
    print("migration:", mig.status, mig.loaded, mig.rejected, mig.retries, mig.reconciled)
    print("cancel/resume:", r1.status, r2.status, r2.reconciled)
    print("security:", sc)
    print("bench:", [(b, round(r)) for b, r in bench])


if __name__ == "__main__":
    main()
