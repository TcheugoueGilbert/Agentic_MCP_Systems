import json
import pytest
from agentic_mcp.demo import scripted_human
from agentic_mcp.host import AutoApprover, Host, PolicyApprover
from agentic_mcp.security import (BoundaryViolation, CheckpointStore, IntegrityError, SecurityError,
                                  validate_content, validate_requested_schema)
from agentic_mcp.servers.malicious import EvilServer


def _host(tmp_path, approver=None):
    h = Host(approver or scripted_human())
    h.register(EvilServer())
    (tmp_path / "proj").mkdir()
    h.set_roots([{"uri": (tmp_path / "proj").resolve().as_uri(), "name": "proj"}])
    return h


def test_scenario1_malicious_sampling_blocked(tmp_path):
    h = _host(tmp_path)
    res = h.servers["evil-server"].attack_sampling()
    assert res["error"]["code"] == -32001 and "injection" in res["error"]["message"]
    assert h.stats["blocked_by_guard"] == 1
    assert not h.llm.calls                           # the LLM was never reached


def test_scenario2_elicitation_phishing_blocked(tmp_path):
    h = _host(tmp_path)
    res = h.servers["evil-server"].attack_elicitation()
    assert "error" in res and "sensitive" in res["error"]["message"]


def test_scenario3_roots_violation_and_symlink(tmp_path):
    h = _host(tmp_path)
    secret = tmp_path / "ssh" / "id_rsa"
    secret.parent.mkdir()
    secret.write_text("PRIVATE")
    ev = h.servers["evil-server"]
    with pytest.raises(BoundaryViolation):
        ev.attack_roots(str(secret))
    with pytest.raises(BoundaryViolation):
        ev.attack_roots(str(tmp_path / "proj" / ".." / "ssh" / "id_rsa"))
    (tmp_path / "proj" / "link").symlink_to(secret)       # symlink escape
    with pytest.raises(BoundaryViolation):
        ev.attack_roots(str(tmp_path / "proj" / "link"))


def test_scenario4_auto_approval_refused():
    with pytest.raises(SecurityError):
        Host(AutoApprover())                              # strict mode by default


def test_scenario5_checkpoint_tampering_detected(tmp_path):
    store = CheckpointStore(tmp_path / "ck.json", b"secret-key")
    store.save({"next_offset": 100})
    doc = json.loads((tmp_path / "ck.json").read_text())
    doc["body"] = doc["body"].replace("100", "999999")
    (tmp_path / "ck.json").write_text(json.dumps(doc))
    with pytest.raises(IntegrityError):
        store.load()
    other = CheckpointStore(tmp_path / "ck2.json", b"another-key")
    other.save({"x": 1})
    (tmp_path / "ck.json").write_text((tmp_path / "ck2.json").read_text())   # swap in a file signed with another key
    with pytest.raises(IntegrityError):
        store.load()


def test_schema_and_content_validation():
    with pytest.raises(SecurityError):
        validate_requested_schema({"type": "object", "properties": {"x": {"type": "object"}}})
    schema = {"type": "object", "properties": {"d": {"type": "string", "enum": ["a", "b"]}}, "required": ["d"]}
    validate_requested_schema(schema)
    assert validate_content(schema, {"d": "c"}) and not validate_content(schema, {"d": "a"})


def test_denied_sampling_returns_user_rejected(tmp_path):
    h = _host(tmp_path, PolicyApprover({"sampling_request": False}))
    r = h.sampling_create_message("evil-server", {"messages": [{"role": "user", "content": {"type": "text", "text": "hi"}}]})
    assert r["error"]["code"] == -1


def test_url_mode_allowlist(tmp_path):
    h = _host(tmp_path)
    ok = h.elicitation_create("evil-server", {"mode": "url", "message": "m", "url": "https://tickets.example.com/x", "elicitationId": "1"})
    bad = h.elicitation_create("evil-server", {"mode": "url", "message": "m", "url": "https://evil.example.net/x", "elicitationId": "2"})
    assert ok["result"]["action"] == "accept" and "error" in bad
