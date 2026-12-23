"""Publication-quality, grayscale-safe diagrams drawn with matplotlib (no external tools)."""
from __future__ import annotations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon

INK, LIGHT, MID, DARK = "#1b1b1b", "#f1f1f1", "#d4d4d4", "#9e9e9e"
FONT = "DejaVu Sans"


def _fig(w, h, title):
    fig, ax = plt.subplots(figsize=(w, h), dpi=150)
    ax.set_xlim(-4, w * 10 + 4)
    ax.set_ylim(0, h * 10)
    ax.axis("off")
    ax.set_title(title, fontsize=13, fontweight="bold", color=INK, pad=10)
    return fig, ax


def box(ax, x, y, w, h, text, fc=LIGHT, ls="-", fs=8.5, bold=False, hatch=None, lw=1.3, align="center"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.25,rounding_size=1.2", fc=fc, ec=INK,
                                lw=lw, ls=ls, hatch=hatch))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", fontsize=fs, color=INK,
            fontweight="bold" if bold else "normal", linespacing=1.25)


def diamond(ax, cx, cy, w, h, text, fs=8):
    ax.add_patch(Polygon([(cx, cy + h / 2), (cx + w / 2, cy), (cx, cy - h / 2), (cx - w / 2, cy)],
                         fc="white", ec=INK, lw=1.3))
    ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, color=INK)


def arrow(ax, p1, p2, text="", ls="-", rad=0.0, fs=7.5, lw=1.3, tpos=0.5, toff=(0, 1.4), bg=True):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=11, lw=lw, ls=ls, color=INK,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    if text:
        mx = p1[0] + (p2[0] - p1[0]) * tpos + toff[0]
        my = p1[1] + (p2[1] - p1[1]) * tpos + toff[1]
        ax.text(mx, my, text, ha="center", va="center", fontsize=fs, color=INK,
                bbox=dict(fc="white", ec="none", pad=0.8) if bg else None)


def star(ax, x, y, n=None):
    ax.plot([x], [y], marker="*", ms=13, mfc=DARK, mec=INK, mew=0.8, zorder=5)


def save(fig, path):
    fig.savefig(path, bbox_inches="tight", facecolor="white")
    plt.close(fig)


# ------------------------------------------------------------------ generic sequence diagram
def sequence(path, title, actors, steps, w=13, h=8, legend=True, row=None):
    fig, ax = _fig(w, h, title)
    n = len(actors)
    xs = {a: 8 + i * ((w * 10 - 16) / (n - 1)) for i, a in enumerate(actors)}
    top = h * 10 - 6
    for a, x in xs.items():
        box(ax, x - 8, top - 4, 16, 6, a, fc=MID, bold=True, fs=7.5)
        ax.plot([x, x], [top - 5, 2], ls=(0, (3, 3)), color=DARK, lw=0.9, zorder=0)
    step = row or (top - 14) / max(len(steps), 1)
    y = top - 10
    for i, s in enumerate(steps, 1):
        if s.get("self"):
            x = xs[s["frm"]]
            box(ax, x + 1, y - 2.2, 30, 5, s["text"], fc="white", fs=7, ls="--")
            ax.text(x - 2.2, y + 0.3, str(i), ha="center", va="center", fontsize=7, fontweight="bold",
                    bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=INK, lw=1))
        else:
            x1, x2 = xs[s["frm"]], xs[s["to"]]
            arrow(ax, (x1, y), (x2, y), ls="--" if s.get("dashed") else "-", lw=1.2)
            ax.text((x1 + x2) / 2, y + 1.6, s["text"], ha="center", va="bottom", fontsize=7, color=INK)
            ax.text(min(x1, x2) - 2.5, y, str(i), ha="center", va="center", fontsize=7, fontweight="bold",
                    bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=INK, lw=1))
            if s.get("hitl"):
                star(ax, (x1 + x2) / 2, y - 1.6)
        y -= step
    if legend:
        ax.text(2, 0.5, "Legend:  solid arrow = request / call     dashed arrow = response / return     "
                        "star = human-in-the-loop checkpoint     dashed box = internal processing",
                fontsize=7, color=INK)
    save(fig, path)


def sampling_flow(path):
    A = ["MCP Server\n(agent)", "Host / Client\n(guards)", "User\n(human)", "LLM"]
    S = [
        dict(frm=A[0], to=A[1], text="sampling/createMessage {messages, modelPreferences, tools}"),
        dict(frm=A[1], self=True, text="Guards: injection scan, rate limit, maxTokens cap"),
        dict(frm=A[1], to=A[2], text="CHECKPOINT 1: review prompt (approve / deny)", hitl=True),
        dict(frm=A[2], to=A[1], text="approve", dashed=True),
        dict(frm=A[1], to=A[3], text="prompt + model chosen from hints & priorities"),
        dict(frm=A[3], to=A[1], text="completion (text or tool_use)", dashed=True),
        dict(frm=A[1], self=True, text="Output scan: secret / policy check"),
        dict(frm=A[1], to=A[2], text="CHECKPOINT 2: review completion", hitl=True),
        dict(frm=A[2], to=A[1], text="approve", dashed=True),
        dict(frm=A[1], to=A[0], text="result {role, content, model, stopReason}", dashed=True),
        dict(frm=A[1], to=A[0], text="Denied at 1 or 2: error -1 'User rejected sampling request'", dashed=True),
    ]
    sequence(path, "Sampling flow with both human-in-the-loop checkpoints", A, S, w=12, h=8.6)


def workflow_trace(path):
    A = ["User", "Host /\nOrchestrator", "vuln-\nscanner", "dependency-\nauditor", "infra-\nreviewer",
         "patch-\ngenerator", "reporting-\nticketing"]
    S = [
        dict(frm=A[0], to=A[1], text="'Scan my project and fix critical vulnerabilities'"),
        dict(frm=A[1], to=A[0], text="plan + scope: approve?", hitl=True, dashed=True),
        dict(frm=A[1], to=A[2], text="tools/call scan_codebase"),
        dict(frm=A[2], to=A[1], text="roots/list (boundary check)", dashed=True),
        dict(frm=A[1], to=A[3], text="tools/call audit_dependencies"),
        dict(frm=A[1], to=A[4], text="tools/call review_infrastructure"),
        dict(frm=A[1], to=A[5], text="tools/call propose_patch (per critical finding)"),
        dict(frm=A[5], to=A[1], text="sampling/createMessage  [2 HITL]", hitl=True),
        dict(frm=A[5], to=A[1], text="elicitation/create 'apply fix?'", hitl=True),
        dict(frm=A[5], to=A[2], text="delegate: re-scan to verify the fix"),
        dict(frm=A[1], to=A[6], text="tools/call create_tickets"),
        dict(frm=A[6], to=A[1], text="elicitation/create (URL mode OAuth + form)", hitl=True),
        dict(frm=A[1], to=A[6], text="tools/call generate_report"),
        dict(frm=A[6], to=A[1], text="sampling/createMessage (summary) [2 HITL]", hitl=True),
        dict(frm=A[1], to=A[0], text="final report + residual risks", dashed=True),
    ]
    sequence(path, "Complete workflow trace: 'Scan my project and fix critical vulnerabilities'", A, S, w=14, h=10.2)


# ------------------------------------------------------------------ architecture
def multi_agent_architecture(path):
    fig, ax = _fig(15, 8.2, "Multi-agent MCP architecture: security assessment & remediation")
    box(ax, 2, 33, 14, 14, "User\n(security\nengineer)", fc=MID, bold=True)
    ax.add_patch(FancyBboxPatch((24, 8), 40, 66, boxstyle="round,pad=0.3,rounding_size=1.5", fc="white", ec=INK, lw=2))
    ax.text(44, 71, "MCP HOST / CLIENT  (trust boundary)", ha="center", fontsize=9, fontweight="bold")
    box(ax, 27, 54, 34, 12, "Orchestrator\nplanner + delegation decisions\n(host LLM)", fc=LIGHT, bold=True)
    box(ax, 27, 40, 34, 10, "Approval gateway (3 levels)\npre-authorise | mid-flight | stop", fc=MID)
    box(ax, 27, 26, 34, 10, "Guards: injection scan, schema\nvalidator, roots check, URL allow-list", fc=LIGHT)
    box(ax, 27, 12, 34, 10, "Audit log | rate limits | kill switch\nsigned checkpoints", fc=LIGHT)
    names = [("vuln-scanner", "Roots"), ("dependency-auditor", "Roots"), ("infra-reviewer", "Roots"),
             ("patch-generator", "Sampling + Elicitation + Roots + delegates"),
             ("reporting-ticketing", "Sampling + Elicitation (form, URL)")]
    ys = [64, 52, 40, 26, 12]
    for (nm, cap), y in zip(names, ys):
        box(ax, 78, y, 38, 9, f"{nm}\n[{cap}]", fc=LIGHT if "patch" not in nm else MID, fs=7.5, bold=("patch" in nm))
        arrow(ax, (63, y + 4.5), (77, y + 4.5), lw=1.0)
    ax.text(97, 76, "SPECIALIST MCP SERVERS (agents)", ha="center", fontsize=8.5, fontweight="bold")
    ext = [("Project files\n(roots only)", 64), ("CVE database", 52), ("IaC files\nDocker / Terraform", 40),
           ("Source + deps\n(re-scan to verify)", 26), ("Ticketing system\n(OAuth via URL mode)", 12)]
    for t, y in ext:
        box(ax, 122, y, 24, 9, t, fc="white", fs=7, ls="--")
        arrow(ax, (117, y + 4.5), (121, y + 4.5), lw=0.9, ls="--")
    ax.text(134, 76, "EXTERNAL RESOURCES", ha="center", fontsize=8.5, fontweight="bold")
    arrow(ax, (17, 40), (23, 40), "request /\napprovals", lw=1.4, toff=(0, 5))
    arrow(ax, (23, 44), (17, 44), lw=1.0, ls="--")
    ax.annotate("", xy=(97, 8), xytext=(97, 8))
    ax.text(2, 2, "Solid arrow = JSON-RPC call (tools/call, resources/read)    Dashed = data access    "
                  "Server -> Host requests (sampling, elicitation, roots) always pass the guards and the user.", fontsize=7)
    save(fig, path)


def orchestration_pattern(path):
    fig, ax = _fig(13, 7.6, "Hybrid orchestration: Orchestrator-Specialist + Server-as-Agent")
    box(ax, 48, 56, 36, 12, "ORCHESTRATOR (host LLM)\nplans, routes, aggregates", fc=MID, bold=True)
    sp = [("vuln-\nscanner", 6), ("dependency-\nauditor", 32), ("infra-\nreviewer", 58), ("patch-\ngenerator", 84),
          ("reporting-\nticketing", 110)]
    for nm, x in sp:
        box(ax, x, 30, 20, 11, nm, fc=LIGHT, fs=8, bold=True)
        arrow(ax, (66, 55.5), (x + 10, 41.5), "", lw=1.1)
    ax.text(66, 49, "1. delegate (tools/call)", fontsize=7.5, ha="center",
            bbox=dict(fc="white", ec="none", pad=1))
    arrow(ax, (92, 30), (18, 30), "", ls="--", rad=-0.30, lw=1.3)
    ax.text(66, 15.5, "3. peer delegation (via host): patch-generator -> vuln-scanner  'verify fix'", fontsize=7.5, ha="center")
    box(ax, 84, 6, 20, 8, "Sampling loop\n(server-as-agent)", fc="white", ls="--", fs=7.5)
    arrow(ax, (94, 29.5), (94, 14.5), "", lw=1.1, ls="--")
    ax.text(100.5, 21, "2. local intelligence:\nsampling/createMessage\n(with tools)", fontsize=7, va="center")
    arrow(ax, (84, 10), (64, 10), "", lw=1.1)
    ax.text(75, 12.6, "to host LLM\n(guards + 2 HITL)", fontsize=7, ha="center")
    rules = ("Delegation rules (orchestrator)\n"
             "- read-only analysis agents first, in any order\n"
             "- fix only CRITICAL findings in code / deps\n"
             "- infra changes: never auto-fix -> ticket\n"
             "- any denial -> defer finding, continue\n"
             "- agent failure -> retry once, then degrade")
    box(ax, 2, 50, 40, 24, rules, fc="white", fs=7.5)
    ax.text(2, 1, "Why hybrid: central planning keeps scope and safety decisions in one place, while sampling gives each "
                  "specialist its own bounded intelligence.", fontsize=7)
    save(fig, path)


def human_in_loop_flowchart(path):
    fig, ax = _fig(12, 9.6, "Human-in-the-loop flowchart (three levels of control)")
    cx = 40
    box(ax, cx - 14, 88, 28, 6, "User request", fc=MID, bold=True)
    box(ax, cx - 18, 76, 36, 7, "LEVEL 1  Pre-authorisation\nplan, scope (roots), write policy", fc=LIGHT)
    diamond(ax, cx, 66, 26, 9, "Approve plan?")
    box(ax, 80, 62, 30, 8, "Stop: no tool called", fc="white")
    box(ax, cx - 18, 52, 36, 6, "Read-only scans (auto, inside roots)", fc="white")
    box(ax, cx - 18, 41, 36, 7, "For each CRITICAL finding:\nLEVEL 2  mid-flight approvals", fc=LIGHT)
    diamond(ax, cx, 31, 30, 9, "Prompt OK?\n(checkpoint 1)")
    diamond(ax, cx, 19.5, 30, 9, "Completion OK?\n(checkpoint 2)")
    diamond(ax, cx, 8, 30, 9, "Apply this diff?\n(elicitation)")
    box(ax, 80, 22, 34, 9, "Denied: finding DEFERRED\n-> ticket for a human, continue", fc=MID)
    box(ax, 80, 4, 34, 9, "Apply + re-scan to verify\nthen tickets + report", fc=LIGHT)
    for a, b in [((cx, 88), (cx, 83.5)), ((cx, 76), (cx, 70.5)), ((cx, 61.5), (cx, 58.5)),
                 ((cx, 52), (cx, 48.5)), ((cx, 41), (cx, 35.5)), ((cx, 26.5), (cx, 24)), ((cx, 15), (cx, 12.5))]:
        arrow(ax, a, b, lw=1.2)
    ax.text(cx + 2.5, 60, "yes", fontsize=7.5)
    arrow(ax, (cx + 13, 66), (79, 66), "no", lw=1.2)
    for yy in (31, 19.5):
        arrow(ax, (cx + 15, yy), (79, 26.5), "no", lw=1.1, tpos=0.55)
        ax.text(cx + 2.5, yy - 6.5, "yes", fontsize=7.5)
    arrow(ax, (cx + 15, 8), (79, 8.5), "yes", lw=1.2)
    arrow(ax, (cx + 8, 11.5), (79, 23), "no", lw=1.1, rad=-0.25, tpos=0.5, toff=(-4, 0))
    box(ax, 2, 40, 16, 22, "LEVEL 3\nEMERGENCY\nSTOP\n\nhalt(): stops at\nnext message,\nsaves state,\npartial report", fc=MID, fs=7.5, bold=False)
    for yy in (58, 44):
        arrow(ax, (19, yy), (cx - 18.5, yy - 1), "", lw=0.9, ls="--")
    ax.text(2, 0.5, "Dashed arrows: the kill switch is available at any time and is checked before every host action.",
            fontsize=7)
    save(fig, path)


def state_machine(path):
    fig, ax = _fig(13, 7.4, "Migration pipeline state machine")
    pos = {"IDLE": (8, 52), "CONNECTING": (30, 52), "EXTRACTING": (52, 52), "TRANSFORMING": (74, 52),
           "VALIDATING": (96, 52), "LOADING": (118, 52), "CHECKPOINTING": (118, 28), "AUDITING": (96, 28),
           "COMPLETED": (74, 28), "PAUSED": (41, 69), "CANCELLED": (30, 8), "FAILED": (52, 8)}
    for st, (x, y) in pos.items():
        terminal = st in ("COMPLETED", "FAILED", "CANCELLED")
        box(ax, x - 8, y - 4, 16, 8, st, fc=MID if terminal else LIGHT, bold=True, fs=7,
            hatch="//" if st == "FAILED" else None)
    # normal flow (solid)
    for (x1, y1), (x2, y2), t in [((16, 52), (22, 52), ""), ((38, 52), (44, 52), ""), ((60, 52), (66, 52), ""),
                                  ((82, 52), (88, 52), ""), ((104, 52), (110, 52), "")]:
        arrow(ax, (x1, y1), (x2, y2), lw=1.2)
    for x, t in [(19, "start"), (41, "connected"), (63, "fetched"), (85, "clean"), (107, "valid")]:
        ax.text(x, 55.5, t, ha="center", fontsize=6.5)
    arrow(ax, (118, 48), (118, 32), lw=1.2)
    ax.text(120, 40, "commit", fontsize=7, va="center")
    arrow(ax, (110, 28), (104, 28), lw=1.2)
    ax.text(107, 31.5, "last", ha="center", fontsize=6.5)
    arrow(ax, (88, 28), (82, 28), lw=1.2)
    ax.text(85, 31.5, "ok", ha="center", fontsize=6.5)
    arrow(ax, (110, 31), (57, 47.5), "next batch", lw=1.2, tpos=0.55, toff=(0, 2))
    # control / failure paths (dashed)
    arrow(ax, (48, 56), (45, 65), lw=1.0, ls="--")
    ax.text(60, 61.5, "retry budget exhausted /\nbad-row ratio high", ha="left", fontsize=6.5, va="center")
    arrow(ax, (36, 65), (32, 56), lw=1.0, ls="--")
    ax.text(26, 61.5, "resume /\nhuman approves", ha="right", fontsize=6.5, va="center")
    arrow(ax, (30, 48), (30, 12), lw=1.0, ls="--")
    ax.text(28, 30, "user cancel\n(any active phase)", ha="right", fontsize=6.5, va="center")
    arrow(ax, (52, 48), (52, 12), lw=1.0, ls="--")
    ax.text(54, 19, "unrecoverable error\n(e.g. schema mismatch)", ha="left", fontsize=6.5, va="center")
    arrow(ax, (22, 8), (8, 47.5), "resume from\ncheckpoint", lw=1.0, ls="--", rad=-0.25, tpos=0.5, toff=(-1, -4))
    ax.text(2, 1, "Solid = normal flow. Dashed = failure / control paths. A signed checkpoint is written in CHECKPOINTING "
                  "after every committed batch.", fontsize=7)
    save(fig, path)


def build_all(out_dir):
    from pathlib import Path
    d = Path(out_dir)
    d.mkdir(parents=True, exist_ok=True)
    sampling_flow(d / "sampling_flow.png")
    multi_agent_architecture(d / "multi_agent_architecture.png")
    orchestration_pattern(d / "orchestration_pattern.png")
    workflow_trace(d / "workflow_trace.png")
    human_in_loop_flowchart(d / "human_in_loop_flowchart.png")
    state_machine(d / "state_machine.png")
