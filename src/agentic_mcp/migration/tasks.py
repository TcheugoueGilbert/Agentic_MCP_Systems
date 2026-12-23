"""Async Tasks pattern (MCP experimental, spec 2025-11-25): tasks/get, tasks/result, tasks/cancel, tasks/list."""
from __future__ import annotations

import threading
import time
import uuid
from datetime import datetime, timezone

from .. import jsonrpc as rpc
from .pipeline import CancelToken

TERMINAL = {"completed", "failed", "cancelled"}


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class TaskManager:
    def __init__(self) -> None:
        self.tasks: dict[str, dict] = {}
        self.notifications: list[dict] = []
        self.messages: list[dict] = []          # captured JSON-RPC for the appendix

    def _notify(self, t: dict) -> None:
        self.notifications.append(rpc.notification("notifications/tasks/status", {"task": self._pub(t)}))

    @staticmethod
    def _pub(t: dict) -> dict:
        return {k: t[k] for k in ("taskId", "status", "statusMessage", "createdAt", "lastUpdatedAt", "ttl", "pollInterval")}

    def create(self, make_pipeline, ttl_ms: int = 3_600_000) -> dict:
        """`make_pipeline(progress_cb, cancel_token)` -> object with .run() returning a result."""
        req = rpc.request("tools/call", {"name": "run_migration", "arguments": {"records": 0},
                                         "task": {"ttl": ttl_ms}})
        tid = str(uuid.uuid4())
        tok = CancelToken()
        t = {"taskId": tid, "status": "working", "statusMessage": "Migration started", "createdAt": _now(),
             "lastUpdatedAt": _now(), "ttl": ttl_ms, "pollInterval": 1000, "cancel": tok, "result": None,
             "progress": {"progress": 0, "total": 0}}
        self.tasks[tid] = t
        create_res = rpc.response(req["id"], {"task": self._pub(t)})
        self.messages += [req, create_res]

        def progress(p: dict) -> None:
            t["progress"] = p
            t["statusMessage"] = p["message"]
            t["lastUpdatedAt"] = _now()
            self.notifications.append(rpc.notification("notifications/progress", {"progressToken": tid, **p}))

        def work() -> None:
            try:
                pipe = make_pipeline(progress, tok)
                res = pipe.run()
                t["result"] = res
                t["status"] = {"completed": "completed", "cancelled": "cancelled"}.get(res.status, "failed")
                t["statusMessage"] = f"Migration {res.status}: {res.loaded} rows loaded"
            except Exception as exc:  # noqa: BLE001
                t["status"], t["statusMessage"] = "failed", f"{type(exc).__name__}: {exc}"
            t["lastUpdatedAt"] = _now()
            self._notify(t)

        threading.Thread(target=work, daemon=True).start()
        return self._pub(t)

    def get(self, tid: str) -> dict:
        req = rpc.request("tasks/get", {"taskId": tid})
        res = rpc.response(req["id"], self._pub(self.tasks[tid]) | {"progress": self.tasks[tid]["progress"]})
        self.messages += [req, res]
        return res["result"]

    def result(self, tid: str, timeout: float = 60) -> dict:
        t0 = time.time()
        while self.tasks[tid]["status"] not in TERMINAL and time.time() - t0 < timeout:
            time.sleep(0.02)
        t = self.tasks[tid]
        req = rpc.request("tasks/result", {"taskId": tid})
        r = t["result"]
        body = {"isError": t["status"] != "completed", "structuredContent": {
            "status": r.status if r else t["status"], "loaded": r.loaded if r else None,
            "rejected": r.rejected if r else None}, "_meta": {"io.modelcontextprotocol/related-task": {"taskId": tid}}}
        self.messages += [req, rpc.response(req["id"], body)]
        return body

    def cancel(self, tid: str) -> dict:
        self.tasks[tid]["cancel"].cancel()
        req = rpc.request("tasks/cancel", {"taskId": tid})
        res = rpc.response(req["id"], self._pub(self.tasks[tid]))
        self.messages += [req, res]
        return res["result"]

    def list(self) -> dict:
        return {"tasks": [self._pub(t) for t in self.tasks.values()]}
