import json
import shutil
from pathlib import Path
from agentic_mcp.demo import scripted_human
from agentic_mcp.orchestrator import Orchestrator, build_host

SAMPLE = Path(__file__).resolve().parents[1] / "sample_project"
REQ = "Scan my project for security issues and fix critical vulnerabilities"


def run(tmp_path, human):
    host = build_host(human)
    orc = Orchestrator(host)
    return host, orc.assess(REQ, str(SAMPLE), str(tmp_path / "out"))


def test_end_to_end_fixes_and_verifies(tmp_path):
    before = (SAMPLE / "app.py").read_text()
    host, res = run(tmp_path, scripted_human())
    assert res["status"] == "completed" and res["stats"]["fixed"] == 9
    assert all(o["verified"] for o in res["outcomes"])
    assert (SAMPLE / "app.py").read_text() == before            # original untouched
    fixed = (tmp_path / "out" / "workspace" / "app.py").read_text()
    assert "eval(" not in fixed.replace("literal_eval(", "") and "?" in fixed
    assert host.trace.find("sampling/createMessage") and host.trace.find("elicitation/create")
    assert res["stats"]["approvals"]["blocked_by_guard"] == 0


def test_user_denies_patches_are_deferred(tmp_path):
    host, res = run(tmp_path, scripted_human({"sampling_request": False}))
    assert res["status"] == "completed" and res["stats"]["fixed"] >= 2     # dependency fixes need no sampling
    assert any(o["status"] == "deferred" for o in res["outcomes"])
    assert res["stats"]["tickets"] > 0


def test_plan_not_authorised_stops_everything(tmp_path):
    host, res = run(tmp_path, scripted_human({"plan": False}))
    assert res["status"] == "not_authorised" and not host.trace.find("tools/call")


def test_emergency_stop(tmp_path):
    human = scripted_human()
    host = build_host(human)
    original = human.decide
    calls = {"n": 0}

    def decide(req):
        calls["n"] += 1
        if calls["n"] == 6:
            host.halt("user pressed stop")
        return original(req)
    human.decide = decide
    res = Orchestrator(host).assess(REQ, str(SAMPLE), str(tmp_path / "out"))
    assert res["status"] == "halted" and res["findings"]


def test_interactive_approver_fills_forms(tmp_path, monkeypatch):
    from agentic_mcp.host import InteractiveApprover
    answers = iter(["y"] * 3)                       # not used by forms; plan/sampling use y/N
    def fake_input(prompt=""):
        if "Decision" in prompt:
            return "apply"
        if "backup" in prompt:
            return ""                               # keep default (True)
        if "project key" in prompt:
            return "SEC"
        if "Minimum severity" in prompt:
            return "high"
        if "Owning team" in prompt:
            return "AppSec"
        if "Notification channel" in prompt:
            return "none"
        if "snippets" in prompt:
            return "n"
        return "y"
    monkeypatch.setattr("builtins.input", fake_input)
    host = build_host(InteractiveApprover())
    res = Orchestrator(host).assess(REQ, str(SAMPLE), str(tmp_path / "out"))
    assert res["status"] == "completed" and res["stats"]["fixed"] == 9 and res["stats"]["tickets"] > 0
