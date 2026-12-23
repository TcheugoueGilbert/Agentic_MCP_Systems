"""Resilient, resumable, idempotent migration pipeline (Task 4A).

Legacy rows -> transform -> validate -> load into a new SQLite DB, in batches.
A virtual clock makes back-off instant while still recording the schedule.
"""
from __future__ import annotations

import hashlib
import random
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from ..security import CheckpointStore, IntegrityError

# ---------------------------------------------------------------- errors
class TransientError(Exception):
    pass


class NetworkTimeout(TransientError):
    pass


class DbConnectionLost(TransientError):
    pass


class McpConnectionDropped(TransientError):
    pass


class RateLimited(TransientError):
    def __init__(self, retry_after: float = 2.0):
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- state machine
class Phase:
    IDLE, CONNECTING, EXTRACTING, TRANSFORMING, VALIDATING, LOADING = (
        "IDLE", "CONNECTING", "EXTRACTING", "TRANSFORMING", "VALIDATING", "LOADING")
    CHECKPOINTING, AUDITING, COMPLETED, PAUSED, FAILED, CANCELLED = (
        "CHECKPOINTING", "AUDITING", "COMPLETED", "PAUSED", "FAILED", "CANCELLED")


TRANSITIONS = {
    Phase.IDLE: {Phase.CONNECTING},
    Phase.CONNECTING: {Phase.EXTRACTING, Phase.PAUSED, Phase.FAILED, Phase.CANCELLED},
    Phase.EXTRACTING: {Phase.TRANSFORMING, Phase.PAUSED, Phase.CANCELLED, Phase.FAILED, Phase.AUDITING},
    Phase.TRANSFORMING: {Phase.VALIDATING, Phase.CANCELLED, Phase.FAILED},
    Phase.VALIDATING: {Phase.LOADING, Phase.PAUSED, Phase.CANCELLED, Phase.FAILED},
    Phase.LOADING: {Phase.CHECKPOINTING, Phase.PAUSED, Phase.CANCELLED, Phase.FAILED},
    Phase.CHECKPOINTING: {Phase.EXTRACTING, Phase.AUDITING, Phase.CANCELLED},
    Phase.PAUSED: {Phase.CONNECTING, Phase.EXTRACTING, Phase.LOADING, Phase.FAILED, Phase.CANCELLED},
    Phase.AUDITING: {Phase.COMPLETED},
    Phase.COMPLETED: set(), Phase.FAILED: set(), Phase.CANCELLED: {Phase.CONNECTING},
}


class VirtualClock:
    def __init__(self) -> None:
        self.t = 0.0
        self.sleeps: list[float] = []

    def sleep(self, s: float) -> None:
        self.sleeps.append(s)
        self.t += s

    def advance(self, s: float) -> None:
        self.t += s


class CancelToken:
    def __init__(self) -> None:
        self._e = threading.Event()

    def cancel(self) -> None:
        self._e.set()

    @property
    def cancelled(self) -> bool:
        return self._e.is_set()


# ---------------------------------------------------------------- sources & faults
def _legacy_row(i: int) -> dict:
    h = int(hashlib.md5(str(i).encode()).hexdigest(), 16)
    bad = (h % 200 == 0)                                    # ~0.5 % corrupted records
    return {"id": i, "full_name": f"Customer {i:08d}", "email": f"user{i}@example.com" if not bad else f"broken-{i}",
            "dob": f"{1 + h % 28:02d}/{1 + h % 12:02d}/{1950 + h % 50}", "balance_cents": str(h % 1_000_000),
            "status": ("ACTIVE", "DORMANT", "CLOSED")[h % 3]}


class LegacySource:
    def __init__(self, n: int):
        self.n = n

    def fetch(self, offset: int, size: int) -> list[dict]:
        return [_legacy_row(i) for i in range(offset, min(offset + size, self.n))]


@dataclass
class FaultPlan:
    """Faults fire once at (stage, batch_index): {"extract": {3: NetworkTimeout}}."""
    faults: dict = field(default_factory=dict)

    def maybe_raise(self, stage: str, batch: int) -> None:
        exc = self.faults.get(stage, {}).pop(batch, None)
        if exc is not None:
            raise exc() if isinstance(exc, type) else exc


# ---------------------------------------------------------------- pipeline
@dataclass
class MigrationResult:
    status: str
    extracted: int = 0
    loaded: int = 0
    rejected: int = 0
    retries: dict = field(default_factory=dict)
    transitions: list = field(default_factory=list)
    batches_done: int = 0
    virtual_seconds: float = 0.0
    reconciled: bool = False
    timeline: list = field(default_factory=list)       # (virtual_t, loaded_total, event)
    audit: dict = field(default_factory=dict)


class MigrationPipeline:
    def __init__(self, source: LegacySource, target_db: str | Path, checkpoint: CheckpointStore,
                 batch_size: int = 2500, faults: FaultPlan | None = None, clock: VirtualClock | None = None,
                 cancel: CancelToken | None = None, progress: Callable[[dict], None] | None = None,
                 max_retries: int = 5, dlq_threshold: float = 0.02, on_threshold: Callable[[float], bool] | None = None,
                 run_id: str = "run-1"):
        self.src, self.db_path, self.ckpt = source, str(target_db), checkpoint
        self.batch_size, self.faults, self.clock = batch_size, faults or FaultPlan(), clock or VirtualClock()
        self.cancel, self.progress, self.max_retries = cancel or CancelToken(), progress, max_retries
        self.dlq_threshold, self.on_threshold, self.run_id = dlq_threshold, on_threshold, run_id
        self.res = MigrationResult("idle")
        self.phase = Phase.IDLE
        self.dlq: list[dict] = []
        self.conn: sqlite3.Connection | None = None
        self._window_total = self._window_bad = 0

    # -- state machine
    def _go(self, new: str) -> None:
        if new not in TRANSITIONS[self.phase]:
            raise RuntimeError(f"illegal transition {self.phase} -> {new}")
        self.res.transitions.append((self.phase, new))
        self.phase = new

    def _event(self, name: str) -> None:
        self.res.timeline.append((round(self.clock.t, 3), self.res.loaded, name))

    def _count_retry(self, kind: str) -> None:
        self.res.retries[kind] = self.res.retries.get(kind, 0) + 1

    # -- db
    def _connect(self) -> None:
        if self.conn:
            try:
                self.conn.close()
            except sqlite3.Error:
                pass
        self.conn = sqlite3.connect(self.db_path)
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY, full_name TEXT, email TEXT, dob TEXT,
                                                 balance_cents INTEGER, status TEXT);
            CREATE TABLE IF NOT EXISTS batch_ledger(idem_key TEXT PRIMARY KEY, n INTEGER);
            CREATE TABLE IF NOT EXISTS dead_letter(id INTEGER PRIMARY KEY, reason TEXT);""")

    # -- stages
    @staticmethod
    def transform(row: dict) -> dict:
        d, m, y = row["dob"].split("/")
        return {"id": row["id"], "full_name": row["full_name"].title(), "email": row["email"].lower(),
                "dob": f"{y}-{m}-{d}", "balance_cents": int(row["balance_cents"]), "status": row["status"]}

    @staticmethod
    def validate(rec: dict) -> str | None:
        if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", rec["email"]):
            return "invalid_email"
        try:
            datetime.strptime(rec["dob"], "%Y-%m-%d")
        except ValueError:
            return "invalid_dob"
        return None

    def _with_retry(self, stage: str, batch: int, fn: Callable):
        attempt = 0
        while True:
            try:
                self.faults.maybe_raise(stage, batch)
                return fn()
            except RateLimited as exc:
                self._count_retry("rate_limit")
                self.clock.sleep(exc.retry_after)                  # honour Retry-After
                self.batch_size = max(250, self.batch_size // 2)   # adaptive: smaller batches
                self._event("rate_limit")
            except NetworkTimeout:
                attempt += 1
                self._count_retry("network_timeout")
                if attempt > self.max_retries:
                    raise
                self.clock.sleep(min(30, 2 ** attempt) + random.Random(attempt).random() * 0.1)  # exp. back-off
                self._event("network_timeout")
            except DbConnectionLost:
                attempt += 1
                self._count_retry("db_connection_lost")
                if attempt > self.max_retries:
                    raise
                self.conn.rollback() if self.conn else None
                self._connect()                                    # re-open; resume at last committed batch
                self.clock.sleep(1)
                self._event("db_connection_lost")
            except McpConnectionDropped:
                attempt += 1
                self._count_retry("mcp_connection_dropped")
                if attempt > self.max_retries:
                    raise
                self.clock.sleep(1)                                # re-attach: tasks/get by taskId survives drop
                self._event("mcp_connection_dropped")

    def _load(self, batch_idx: int, recs: list[dict], first: int, last: int) -> None:
        key = hashlib.sha256(f"{self.run_id}:{batch_idx}:{first}:{last}".encode()).hexdigest()
        c = self.conn
        if c.execute("SELECT 1 FROM batch_ledger WHERE idem_key=?", (key,)).fetchone():
            return                                                  # already applied -> exactly-once effect
        with c:                                                     # single transaction
            c.executemany("""INSERT INTO customers VALUES(:id,:full_name,:email,:dob,:balance_cents,:status)
                             ON CONFLICT(id) DO UPDATE SET full_name=excluded.full_name, email=excluded.email,
                             dob=excluded.dob, balance_cents=excluded.balance_cents, status=excluded.status""", recs)
            c.execute("INSERT INTO batch_ledger VALUES(?,?)", (key, len(recs)))

    # -- main loop
    def run(self, resume: bool = False) -> MigrationResult:
        offset, base = 0, MigrationResult("running")
        if resume:
            ck = self.ckpt.load(optional=True)                      # raises IntegrityError on tampering
            if ck:
                st = ck["state"]
                offset = st["next_offset"]
                self.res.extracted, self.res.loaded, self.res.rejected = st["extracted"], st["loaded"], st["rejected"]
                self.res.batches_done = st["batches_done"]
                self.run_id = st["run_id"]
        try:
            self._go(Phase.CONNECTING)
            self._with_retry("connect", -1, self._connect)
            batch_idx = self.res.batches_done
            while offset < self.src.n:
                if self.cancel.cancelled:
                    raise Cancelled()
                if self.phase != Phase.EXTRACTING:
                    self._go(Phase.EXTRACTING)
                rows = self._with_retry("extract", batch_idx, lambda: self.src.fetch(offset, self.batch_size))
                self._with_retry("api", batch_idx, lambda: None)    # external enrichment API call
                self._go(Phase.TRANSFORMING)
                recs = [self.transform(r) for r in rows]
                self._go(Phase.VALIDATING)
                good = []
                for r in recs:
                    why = self.validate(r)
                    if why:
                        self.dlq.append({"id": r["id"], "reason": why})
                        self.res.rejected += 1
                        self._window_bad += 1
                    else:
                        good.append(r)
                self._window_total += len(recs)
                if self._window_total >= 5000 and self._window_bad / self._window_total > self.dlq_threshold:
                    self._go(Phase.PAUSED)                          # too many bad rows: ask a human
                    cont = self.on_threshold(self._window_bad / self._window_total) if self.on_threshold else False
                    self._event("input_required")
                    if not cont:
                        self._go(Phase.CANCELLED)
                        self.res.status = "cancelled"
                        return self._finish()
                    self._go(Phase.LOADING)
                else:
                    self._go(Phase.LOADING)
                if self.cancel.cancelled:
                    raise Cancelled()
                first, last = rows[0]["id"], rows[-1]["id"]
                self._with_retry("load", batch_idx, lambda: self._load(batch_idx, good, first, last))
                self.res.extracted += len(rows)
                self.res.loaded += len(good)
                offset += len(rows)
                batch_idx += 1
                self.res.batches_done = batch_idx
                self.clock.advance(len(rows) / 40_000)              # modelled throughput
                self._go(Phase.CHECKPOINTING)
                self.ckpt.save({"run_id": self.run_id, "next_offset": offset, "extracted": self.res.extracted,
                                "loaded": self.res.loaded, "rejected": self.res.rejected,
                                "batches_done": batch_idx, "batch_size": self.batch_size,
                                "phase": "CHECKPOINTING"})
                self._event("batch_committed")
                if self.progress:
                    self.progress({"progress": offset, "total": self.src.n,
                                   "message": f"batch {batch_idx} committed"})
                self._go(Phase.EXTRACTING if offset < self.src.n else Phase.AUDITING)
            if self.phase != Phase.AUDITING:
                self._go(Phase.AUDITING)
            self.res.audit = self._audit()
            self._go(Phase.COMPLETED)
            self.res.status = "completed"
        except Cancelled:
            self.conn.rollback() if self.conn else None
            self.phase = Phase.CANCELLED
            self.res.transitions.append(("*", Phase.CANCELLED))
            self.ckpt.save({"run_id": self.run_id, "next_offset": offset, "extracted": self.res.extracted,
                            "loaded": self.res.loaded, "rejected": self.res.rejected,
                            "batches_done": self.res.batches_done, "batch_size": self.batch_size,
                            "phase": "CANCELLED"})
            self.res.status = "cancelled"
        except TransientError as exc:
            self.phase = Phase.PAUSED
            self.res.transitions.append(("*", Phase.PAUSED))
            self.res.status = "paused"
            self.res.audit = {"error": str(exc)}
        return self._finish()

    def _audit(self) -> dict:
        c = self.conn
        n, total = c.execute("SELECT COUNT(*), COALESCE(SUM(balance_cents),0) FROM customers").fetchone()
        src_total = sum(int(_legacy_row(i)["balance_cents"]) for i in range(self.src.n)
                        if self.validate(self.transform(_legacy_row(i))) is None)
        self.res.reconciled = (n == self.res.loaded and total == src_total)
        c.executemany("INSERT OR REPLACE INTO dead_letter VALUES(?,?)", [(d["id"], d["reason"]) for d in self.dlq])
        c.commit()
        return {"source_rows": self.src.n, "loaded_rows": n, "rejected_rows": len(self.dlq),
                "balance_sum_target": total, "balance_sum_expected": src_total, "reconciled": self.res.reconciled}

    def _finish(self) -> MigrationResult:
        self.res.virtual_seconds = round(self.clock.t, 3)
        if self.conn:
            self.conn.close()
        return self.res
