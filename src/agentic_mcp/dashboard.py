"""Charts and a self-contained HTML dashboard (images embedded as base64)."""
from __future__ import annotations

import base64
import html
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

C = {"critical": "#b3261e", "high": "#e8710a", "medium": "#f2b01e", "low": "#5f8f4e",
     "blue": "#1f5fbf", "teal": "#0f8b8d", "grey": "#6b7280", "green": "#2e7d32", "red": "#b3261e"}
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.25, "axes.axisbelow": True})


def _save(fig, path):
    fig.tight_layout()
    fig.savefig(path, dpi=150, facecolor="white")
    plt.close(fig)


def chart_severity(res: dict, path):
    cats = ["code", "dependency", "infrastructure"]
    sevs = ["critical", "high", "medium", "low"]
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    bottom = [0] * 3
    for s in sevs:
        vals = [sum(1 for f in res["findings"] if f["category"] == c and f["severity"] == s) for c in cats]
        ax.bar(cats, vals, bottom=bottom, label=s, color=C[s], width=0.55)
        bottom = [b + v for b, v in zip(bottom, vals)]
    for i, b in enumerate(bottom):
        ax.text(i, b + 0.2, str(b), ha="center", fontsize=9, fontweight="bold")
    ax.set_title("Findings by category and severity", fontweight="bold")
    ax.set_ylabel("findings")
    ax.legend(frameon=False, ncol=4, loc="upper right", fontsize=8)
    _save(fig, path)


def chart_before_after(res: dict, path):
    fixed = {o["finding_id"] for o in res["outcomes"] if o["status"] == "applied"}
    sevs = ["critical", "high", "medium"]
    before = [sum(1 for f in res["findings"] if f["severity"] == s) for s in sevs]
    after = [sum(1 for f in res["findings"] if f["severity"] == s and f["id"] not in fixed) for s in sevs]
    fig, ax = plt.subplots(figsize=(6.2, 3.6))
    x = range(3)
    ax.bar([i - 0.2 for i in x], before, 0.38, label="before remediation", color=C["grey"])
    ax.bar([i + 0.2 for i in x], after, 0.38, label="after (human-approved fixes)", color=C["teal"])
    for i, (b, a) in enumerate(zip(before, after)):
        ax.text(i - 0.2, b + 0.2, b, ha="center", fontsize=9)
        ax.text(i + 0.2, a + 0.2, a, ha="center", fontsize=9)
    ax.set_xticks(list(x), sevs)
    ax.set_title("Risk reduction after remediation", fontweight="bold")
    ax.legend(frameon=False, fontsize=8)
    _save(fig, path)


def chart_approvals(res: dict, path):
    a = res["stats"]["approvals"]
    labels = ["requested", "approved", "denied", "blocked by guards"]
    vals = [a["approvals_requested"], a["approved"], a["denied"], a["blocked_by_guard"]]
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    ax.barh(labels[::-1], vals[::-1], color=[C["red"], C["red"], C["green"], C["blue"]])
    for i, v in enumerate(vals[::-1]):
        ax.text(v + 0.5, i, str(v), va="center", fontsize=9)
    ax.set_title("Human-in-the-loop activity", fontweight="bold")
    _save(fig, path)


def chart_messages(res: dict, path):
    m = res["stats"]["methods"]
    items = sorted(m.items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.barh([k for k, _ in items], [v for _, v in items], color=C["blue"])
    for i, (_, v) in enumerate(items):
        ax.text(v + 1, i, str(v), va="center", fontsize=8)
    ax.set_title("JSON-RPC messages by method", fontweight="bold")
    _save(fig, path)


def chart_migration_timeline(mig, path):
    t = [p[0] for p in mig.timeline]
    y = [p[1] for p in mig.timeline]
    fig, ax = plt.subplots(figsize=(6.8, 3.8))
    ax.plot(t, y, color=C["blue"], lw=1.8, label="rows loaded")
    marks = {"network_timeout": ("o", C["red"]), "db_connection_lost": ("s", C["high"]),
             "rate_limit": ("^", C["medium"]), "mcp_connection_dropped": ("D", C["teal"])}
    seen = set()
    for (tt, yy, ev) in mig.timeline:
        if ev in marks:
            mk, col = marks[ev]
            ax.scatter([tt], [yy], marker=mk, s=70, color=col, zorder=5, edgecolor="black",
                       label=ev.replace("_", " ") if ev not in seen else None)
            seen.add(ev)
    ax.set_xlabel("virtual time (s) - includes back-off waits")
    ax.set_ylabel("rows loaded")
    ax.set_title("Migration progress with injected failures", fontweight="bold")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    _save(fig, path)


def chart_retries(mig, path):
    items = list(mig.retries.items()) or [("none", 0)]
    fig, ax = plt.subplots(figsize=(6.2, 3.2))
    ax.bar([k.replace("_", "\n") for k, _ in items], [v for _, v in items], color=C["teal"], width=0.5)
    for i, (_, v) in enumerate(items):
        ax.text(i, v + 0.03, str(v), ha="center", fontsize=9)
    ax.set_title("Recoveries by failure type", fontweight="bold")
    ax.set_ylabel("retries")
    _save(fig, path)


def chart_throughput(bench: list[tuple[int, float]], path):
    fig, ax = plt.subplots(figsize=(6.2, 3.4))
    ax.plot([b for b, _ in bench], [r for _, r in bench], marker="o", color=C["blue"], lw=2)
    for b, r in bench:
        ax.text(b, r * 1.02, f"{r / 1000:.0f}k", ha="center", fontsize=8)
    ax.set_xscale("log")
    ax.set_xlabel("batch size (rows, log scale)")
    ax.set_ylabel("rows / second (measured)")
    ax.set_title("Throughput vs batch size (SQLite, 1 thread)", fontweight="bold")
    _save(fig, path)


def build_charts(res, mig, bench, out_dir) -> dict:
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    paths = {"severity": d / "chart_severity.png", "before_after": d / "chart_before_after.png",
             "approvals": d / "chart_approvals.png", "messages": d / "chart_messages.png",
             "timeline": d / "chart_migration_timeline.png", "retries": d / "chart_retries.png",
             "throughput": d / "chart_throughput.png"}
    chart_severity(res, paths["severity"])
    chart_before_after(res, paths["before_after"])
    chart_approvals(res, paths["approvals"])
    chart_messages(res, paths["messages"])
    chart_migration_timeline(mig, paths["timeline"])
    chart_retries(mig, paths["retries"])
    chart_throughput(bench, paths["throughput"])
    return paths


def _b64(p) -> str:
    return base64.b64encode(Path(p).read_bytes()).decode()


def build_html(res, mig, paths, out_file) -> None:
    s = res["stats"]
    kpis = [("Findings", s["total"]), ("Critical", s["critical"]), ("Fixed (verified)", s["fixed"]),
            ("Tickets opened", s["tickets"]), ("Human approvals", s["approvals"]["approvals_requested"]),
            ("JSON-RPC messages", s["messages"]), ("Rows migrated", f"{mig.loaded:,}"),
            ("Reconciled", "yes" if mig.reconciled else "NO")]
    cards = "".join(f'<div class="card"><div class="v">{v}</div><div class="k">{k}</div></div>' for k, v in kpis)
    imgs = "".join(f'<figure><img src="data:image/png;base64,{_b64(paths[k])}" alt="{k}"></figure>'
                   for k in ("severity", "before_after", "approvals", "messages", "timeline", "retries", "throughput"))
    rows = "".join(
        f"<tr><td><span class='pill {html.escape(f['severity'])}'>{html.escape(f['severity'])}</span></td>"
        f"<td>{html.escape(f['category'])}</td><td>{html.escape(f['rule'])}</td>"
        f"<td>{html.escape(Path(f['file']).name)}:{f['line']}</td><td>{html.escape(f['message'])}</td></tr>"
        for f in res["findings"][:14])
    outs = "".join(f"<tr><td>{html.escape(o['finding_id'])}</td><td>{html.escape(o['status'])}</td>"
                   f"<td>{'yes' if o.get('verified') else '-'}</td></tr>" for o in res["outcomes"])
    a = mig.audit
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Agentic MCP dashboard</title>
<style>body{{font-family:Inter,Arial,sans-serif;margin:0;background:#f4f6fa;color:#1b1f2a}}
header{{background:#14213d;color:#fff;padding:24px 36px}}h1{{margin:0;font-size:22px}}
header p{{margin:6px 0 0;opacity:.8;font-size:13px}}main{{padding:24px 36px;max-width:1280px;margin:auto}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}}
.card{{background:#fff;border-radius:10px;padding:14px;box-shadow:0 1px 3px #0002}}
.v{{font-size:26px;font-weight:700;color:#1f5fbf}}.k{{font-size:12px;color:#555;margin-top:2px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:16px;margin:20px 0}}
figure{{margin:0;background:#fff;border-radius:10px;padding:8px;box-shadow:0 1px 3px #0002}}figure img{{width:100%}}
h2{{font-size:16px;margin:26px 0 8px}}table{{width:100%;border-collapse:collapse;background:#fff;border-radius:10px;overflow:hidden;
box-shadow:0 1px 3px #0002;font-size:13px}}th,td{{padding:8px 10px;text-align:left;border-bottom:1px solid #eee}}th{{background:#eef2fa}}
.pill{{padding:2px 8px;border-radius:10px;color:#fff;font-size:11px;font-weight:600}}
.critical{{background:#b3261e}}.high{{background:#e8710a}}.medium{{background:#c99700}}.low{{background:#5f8f4e}}</style></head>
<body><header><h1>Agentic MCP Security &amp; Migration Dashboard</h1>
<p>Run of the sample project with a scripted human approver - every number comes from the real execution traces.</p></header>
<main><div class="cards">{cards}</div><div class="grid">{imgs}</div>
<h2>Top findings</h2><table><tr><th>Severity</th><th>Category</th><th>Rule</th><th>Location</th><th>Description</th></tr>{rows}</table>
<h2>Remediation outcomes</h2><table><tr><th>Finding</th><th>Status</th><th>Verified by re-scan</th></tr>{outs}</table>
<h2>Migration audit</h2><table><tr><th>Source rows</th><th>Loaded</th><th>Rejected (dead letter)</th><th>Balance reconciliation</th></tr>
<tr><td>{a.get('source_rows')}</td><td>{a.get('loaded_rows')}</td><td>{a.get('rejected_rows')}</td>
<td>{'matched' if a.get('reconciled') else 'MISMATCH'} ({a.get('balance_sum_target')})</td></tr></table>
<h2>Executive summary</h2><p>{html.escape(res.get('summary',''))}</p></main></body></html>"""
    Path(out_file).write_text(doc)
