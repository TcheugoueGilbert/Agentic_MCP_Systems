import json
import pytest
from agentic_mcp.migration.pipeline import (CancelToken, DbConnectionLost, FaultPlan, LegacySource, McpConnectionDropped,
                                            MigrationPipeline, NetworkTimeout, RateLimited)
from agentic_mcp.migration.tasks import TaskManager
from agentic_mcp.security import CheckpointStore, IntegrityError

N = 20000


def make(tmp_path, faults=None, **kw):
    return MigrationPipeline(LegacySource(N), tmp_path / "t.db", CheckpointStore(tmp_path / "c.json", b"k"),
                             batch_size=2000, faults=FaultPlan(faults or {}), **kw)


@pytest.mark.parametrize("stage,exc,key", [("extract", NetworkTimeout, "network_timeout"),
                                           ("load", DbConnectionLost, "db_connection_lost"),
                                           ("api", RateLimited, "rate_limit"),
                                           ("connect", McpConnectionDropped, "mcp_connection_dropped")])
def test_each_failure_recovers_and_reconciles(tmp_path, stage, exc, key):
    idx = -1 if stage == "connect" else 2
    r = make(tmp_path, {stage: {idx: exc}}).run()
    assert r.status == "completed" and r.retries[key] == 1 and r.reconciled
    assert r.loaded + r.rejected == N


def test_invalid_records_go_to_dead_letter(tmp_path):
    r = make(tmp_path).run()
    assert r.rejected > 0 and r.audit["rejected_rows"] == r.rejected


def test_idempotent_replay(tmp_path):
    p = make(tmp_path)
    r1 = p.run()
    r2 = make(tmp_path).run()                      # same run id, same DB: ledger makes replays no-ops
    import sqlite3
    n = sqlite3.connect(tmp_path / "t.db").execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    assert n == r1.loaded == r2.loaded


def test_cancel_then_resume_completes(tmp_path):
    tok = CancelToken()
    seen = []
    p = make(tmp_path, cancel=tok, progress=lambda pr: (seen.append(pr), tok.cancel() if len(seen) == 3 else None))
    r = p.run()
    assert r.status == "cancelled" and r.batches_done == 3
    r2 = make(tmp_path).run(resume=True)
    assert r2.status == "completed" and r2.reconciled and r2.loaded + r2.rejected == N


def test_resume_refuses_tampered_checkpoint(tmp_path):
    make(tmp_path).run()
    doc = json.loads((tmp_path / "c.json").read_text())
    doc["body"] = doc["body"].replace('"next_offset": 20000', '"next_offset": 0')
    (tmp_path / "c.json").write_text(json.dumps(doc))
    with pytest.raises(IntegrityError):
        make(tmp_path).run(resume=True)


def test_async_task_lifecycle(tmp_path):
    tm = TaskManager()
    t = tm.create(lambda prog, tok: make(tmp_path, progress=prog, cancel=tok))
    assert t["status"] == "working"
    out = tm.result(t["taskId"])
    assert out["structuredContent"]["status"] == "completed"
    assert tm.get(t["taskId"])["status"] == "completed"
    assert any(n["method"] == "notifications/tasks/status" for n in tm.notifications)


def test_async_task_cancel(tmp_path):
    tm = TaskManager()
    t = tm.create(lambda prog, tok: MigrationPipeline(LegacySource(2_000_000), tmp_path / "x.db",
                  CheckpointStore(tmp_path / "x.json", b"k"), batch_size=5000, progress=prog, cancel=tok))
    tm.cancel(t["taskId"])
    tm.result(t["taskId"])
    assert tm.tasks[t["taskId"]]["status"] == "cancelled"
