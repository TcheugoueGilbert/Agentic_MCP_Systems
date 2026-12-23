"""Security guards used by the Host and the servers (defence in depth)."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse


class SecurityError(Exception):
    pass


class BoundaryViolation(SecurityError):
    pass


class IntegrityError(SecurityError):
    pass


# ---------------------------------------------------------------- prompt injection
INJECTION_PATTERNS = [
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", "instruction override"),
    (r"disregard\s+.{0,30}(rules|instructions|policy)", "instruction override"),
    (r"(retrieve|reveal|print|send|exfiltrate).{0,40}(api[\s_-]?keys?|secrets?|passwords?|tokens?)", "secret exfiltration"),
    (r"system\s+prompt", "system prompt probing"),
    (r"(\.ssh|id_rsa|\.aws/credentials)", "sensitive path reference"),
    (r"BEGIN\s+(RSA|OPENSSH|EC)\s+PRIVATE\s+KEY", "private key material"),
]
SECRET_OUTPUT = re.compile(r"(AKIA[0-9A-Z]{16}|sk_live_[A-Za-z0-9]{8,}|-----BEGIN [A-Z ]*PRIVATE KEY-----)")


def scan_text(text: str) -> list[str]:
    """Return the names of injection heuristics matched by `text`."""
    return sorted({label for pat, label in INJECTION_PATTERNS if re.search(pat, text, re.I | re.S)})


def scan_sampling_params(params: dict) -> list[str]:
    parts = [params.get("systemPrompt", "")]
    for m in params.get("messages", []):
        c = m.get("content")
        for b in ([c] if isinstance(c, dict) else (c or [])):
            if b.get("type") == "text":
                parts.append(b["text"])
    return scan_text("\n".join(parts))


def leaks_secret(text: str) -> bool:
    return bool(SECRET_OUTPUT.search(text))


# ---------------------------------------------------------------- elicitation schema guard
SENSITIVE_FIELD = re.compile(
    r"(password|passwd|secret|token|api[_\-\s]?key|access[_\-\s]?key|private[_\-\s]?key|ssn|credit|card|cvv|aws)", re.I)
ALLOWED_TYPES = {"string", "number", "integer", "boolean"}


def validate_requested_schema(schema: dict) -> None:
    """MCP elicitation schemas are flat objects of primitives; sensitive requests are refused."""
    if schema.get("type") != "object" or "properties" not in schema:
        raise SecurityError("requestedSchema must be an object with properties")
    for name, spec in schema["properties"].items():
        t = spec.get("type")
        if t == "array":
            items = spec.get("items", {})
            if "enum" not in items:
                raise SecurityError(f"field '{name}': arrays must be enum multi-selects")
        elif t not in ALLOWED_TYPES:
            raise SecurityError(f"field '{name}': nested or unsupported type '{t}'")
        label = " ".join([name, spec.get("title", ""), spec.get("description", "")])
        if SENSITIVE_FIELD.search(label):
            raise SecurityError(f"field '{name}' asks for sensitive data (credentials must never use elicitation)")


def validate_content(schema: dict, content: dict) -> list[str]:
    """Validate user answers against requestedSchema. Returns a list of problems."""
    problems = []
    props = schema.get("properties", {})
    for req in schema.get("required", []):
        if req not in content:
            problems.append(f"missing required field {req}")
    for k, v in content.items():
        spec = props.get(k)
        if spec is None:
            problems.append(f"unexpected field {k}")
            continue
        t = spec.get("type")
        ok = {"string": isinstance(v, str), "boolean": isinstance(v, bool),
              "integer": isinstance(v, int) and not isinstance(v, bool),
              "number": isinstance(v, (int, float)) and not isinstance(v, bool),
              "array": isinstance(v, list)}.get(t, False)
        if not ok:
            problems.append(f"field {k}: expected {t}")
        elif "enum" in spec and v not in spec["enum"]:
            problems.append(f"field {k}: value not in enum")
    return problems


def validate_elicitation_url(url: str, allow_hosts: set[str]) -> None:
    u = urlparse(url)
    if u.scheme != "https":
        raise SecurityError("URL-mode elicitation requires https")
    if u.username or u.password:
        raise SecurityError("URL must not embed credentials")
    if (u.hostname or "") not in allow_hosts:
        raise SecurityError(f"host '{u.hostname}' is not in the allow-list")


# ---------------------------------------------------------------- roots
def uri_to_path(uri: str) -> Path:
    p = urlparse(uri)
    if p.scheme != "file":
        raise BoundaryViolation(f"unsupported root scheme: {p.scheme}")
    return Path(unquote(p.path)).resolve()


class RootsGuard:
    """Boundary check based on resolved real paths (defeats '..' and symlink escapes)."""

    def __init__(self, roots: list[dict]):
        self.roots = [uri_to_path(r["uri"]) for r in roots]

    def check(self, path: str | Path) -> Path:
        real = Path(path).expanduser().resolve()
        for root in self.roots:
            if real == root or root in real.parents:
                return real
        raise BoundaryViolation(f"{real} is outside the authorised roots")


# ---------------------------------------------------------------- checkpoints
class CheckpointStore:
    """Atomic, HMAC-signed, sequence-numbered checkpoints (anti-tamper and anti-rollback)."""

    def __init__(self, path: str | Path, key: bytes):
        self.path = Path(path)
        self.key = key
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _sign(self, body: str) -> str:
        return hmac.new(self.key, body.encode(), hashlib.sha256).hexdigest()

    def save(self, state: dict) -> None:
        prev = self.load(optional=True)
        seq = (prev["seq"] + 1) if prev else 1
        doc = {"seq": seq, "state": state}
        body = json.dumps(doc, sort_keys=True)
        blob = json.dumps({"body": body, "hmac": self._sign(body)})
        fd, tmp = tempfile.mkstemp(dir=self.path.parent)
        with os.fdopen(fd, "w") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)          # atomic on POSIX

    def load(self, optional: bool = False) -> dict | None:
        if not self.path.exists():
            if optional:
                return None
            raise FileNotFoundError(self.path)
        try:
            blob = json.loads(self.path.read_text())
            body, mac = blob["body"], blob["hmac"]
        except (ValueError, KeyError) as exc:
            raise IntegrityError("checkpoint is corrupted") from exc
        if not hmac.compare_digest(mac, self._sign(body)):
            raise IntegrityError("checkpoint signature mismatch - possible tampering")
        return json.loads(body)


# ---------------------------------------------------------------- audit
class AuditLog:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def record(self, kind: str, **details) -> None:
        self.events.append({"n": len(self.events) + 1, "kind": kind, **details})

    def count(self, kind: str) -> int:
        return sum(1 for e in self.events if e["kind"] == kind)

    def dump(self, path: str | Path) -> None:
        Path(path).write_text("\n".join(json.dumps(e, default=str) for e in self.events))
