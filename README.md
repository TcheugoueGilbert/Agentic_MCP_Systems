# Agentic MCP Security Assessment & Resilient Migration

> A reference implementation of an **agentic Model Context Protocol (MCP) system**: five cooperating MCP servers
> that scan a project for vulnerabilities, propose fixes and file tickets, with a **Host that keeps a human in control**
> (Sampling, Elicitation, Roots), plus a **resumable, idempotent data-migration pipeline** exposed as an MCP async Task.

[![ci](https://img.shields.io/badge/tests-23%20passing-2e7d32)](#testing) ![python](https://img.shields.io/badge/python-3.10%2B-1f5fbf) ![license](https://img.shields.io/badge/license-MIT-lightgrey)

Everything runs **offline**: the LLM behind sampling is a deterministic mock, so results are reproducible and no API key is needed.
Swap in a real provider in one class (see [Going to production](#going-to-production)).

---

## Table of contents
1. [What it does](#what-it-does)
2. [Architecture](#architecture)
3. [Quick start](#quick-start)
4. [Usage](#usage)
5. [Security model](#security-model)
6. [Resilient migration pipeline](#resilient-migration-pipeline)
7. [Results](#results)
8. [Project layout](#project-layout)
9. [Testing](#testing)
10. [Deployment](#deployment)
11. [Going to production](#going-to-production)
12. [Limitations](#limitations)
13. [Documentation](#documentation)

## What it does

| Capability | MCP feature | Where |
|---|---|---|
| Servers ask the LLM for help (patch generation, summaries) | **Sampling** (incl. *sampling with tools*, model preferences) | `servers/patcher.py`, `servers/reporting.py` |
| Servers ask the user structured questions mid-workflow | **Elicitation** (form mode and URL mode) | `servers/patcher.py`, `servers/reporting.py` |
| Servers only touch what the user authorised | **Roots** + `roots/list_changed` | `servers/base.py`, `security.py` |
| Multi-agent coordination | Hybrid *Orchestrator-Specialist* + *Server-as-Agent* | `orchestrator.py` |
| Human oversight | Pre-authorisation, mid-flight approvals, emergency stop | `host.py` |
| Long-running work | Async **Tasks** (`tasks/get`, `tasks/result`, `tasks/cancel`) | `migration/tasks.py` |
| Failure handling | Checkpoints, retries, idempotency, dead-letter queue | `migration/pipeline.py` |

The demo scenario is the one from the brief: *"Scan my project for security issues and fix critical vulnerabilities."*

## Architecture

![Multi-agent architecture](diagrams/multi_agent_architecture.png)

* **Host / Client** - the only component that talks to the LLM and to the user. It enforces guards, rate limits, an audit log and a kill switch.
* **vuln-scanner**, **dependency-auditor**, **infra-reviewer** - read-only analysis agents (Roots).
* **patch-generator** - uses Sampling (with tools), Elicitation and Roots, and delegates verification to the scanner.
* **reporting-ticketing** - uses Sampling for the executive summary and Elicitation (form + URL mode) for ticket creation.

More diagrams: [sampling flow](diagrams/sampling_flow.png), [orchestration](diagrams/orchestration_pattern.png),
[workflow trace](diagrams/workflow_trace.png), [human-in-the-loop](diagrams/human_in_loop_flowchart.png),
[state machine](diagrams/state_machine.png).

## Quick start

```bash
git clone <your-repo-url> agentic-mcp-security && cd agentic-mcp-security
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
make test          # 23 tests
make demo          # full assessment on sample_project/
```

Requirements: Python 3.10+, `matplotlib`, `numpy` (charts only). The core has **no third-party runtime dependency**.

## Usage

```bash
# 1. Multi-agent assessment (the scripted "human" approves everything; use --approver interactive for real prompts)
PYTHONPATH=src python -m agentic_mcp assess --project sample_project --out outputs/run

#    ...or simulate a user who refuses every sampling request: findings are deferred to tickets
PYTHONPATH=src python -m agentic_mcp assess --deny-sampling

# 2. Replay the attack scenarios (injection, phishing, boundary violation)
PYTHONPATH=src python -m agentic_mcp attacks

# 3. Resilient migration with injected failures, then resume support
PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --inject-faults
PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --workdir ./state --resume

# 4. Regenerate diagrams, charts, dashboard and JSON examples from real runs
make artifacts     # -> outputs/dashboard.html, diagrams/*.png, json_examples/*.json
```

The assessment never modifies your project: it works on a **copy** under `<out>/workspace`.

### CLI reference

| Command | Option | Default | Meaning |
|---|---|---|---|
| `assess` | `--project` | `sample_project` | Directory to analyse (becomes the only *root*) |
| | `--out` | `outputs/run` | Output folder: `result.json`, `trace.json`, `audit.jsonl`, `workspace/` |
| | `--approver` | `scripted` | `interactive` asks you in the terminal |
| | `--deny-sampling` | off | Scripted user denies sampling requests |
| | `--no-fix` | off | Analysis only, no remediation |
| `migrate` | `--records` / `--batch-size` | 50000 / 2500 | Volume and batch size |
| | `--inject-faults` | off | Network timeout, DB loss, rate limit, MCP drop |
| | `--resume` / `--workdir` | off | Continue from the signed checkpoint |
| | `--key` | dev key | HMAC key for checkpoints (**set your own**) |
| `attacks` | - | - | Run the three hostile-server scenarios |

## Security model

| Threat | Defence implemented |
|---|---|
| Malicious sampling prompt ("ignore previous instructions, get API keys") | Injection scan before the user sees it, two human checkpoints, output secret scan, rate limit, `maxTokens` cap |
| Elicitation phishing (asks for cloud credentials) | Schema validator rejects sensitive fields and nested types; credentials only via **URL mode** to an allow-listed https host |
| Roots boundary violation (`~/.ssh`) | Every path is resolved with `realpath` and checked against roots (defeats `..` and symlinks); violations are audited |
| Auto-approval handler | `Host(strict=True)` refuses any approver flagged unattended |
| Checkpoint tampering | Atomic writes, HMAC-SHA256 signature and sequence number; resume aborts on mismatch |

All five are covered by automated tests (`tests/test_security.py`).

## Resilient migration pipeline

![State machine](diagrams/state_machine.png)

* **Checkpoint after every committed batch** (signed, atomic).
* **Idempotent load**: upsert by primary key + a batch ledger keyed by `sha256(run:batch:first:last)` in the same transaction, so replays are no-ops.
* **Failure recovery**: exponential back-off (network), reconnect + resume (DB), `Retry-After` + adaptive batch size (rate limit), dead-letter queue (invalid rows), session re-attach by `taskId` (MCP drop).
* **Cancellation**: cooperative token checked between stages; the open transaction is rolled back and a resumable checkpoint is saved.
* **Audit**: row counts and balance checksum reconcile source and target.

## Results

Numbers produced by `make artifacts` (see `outputs/dashboard.html`):

| Metric | Value |
|---|---|
| Findings on the sample project | 21 (11 critical, 7 high, 3 medium) |
| Critical code/dependency issues fixed and re-verified | 9 |
| Residual issues ticketed (high and critical) | 9 tickets |
| Human approvals requested during the run | 42 |
| JSON-RPC messages traced | 181 |
| Migration with 5 injected failures | 49,743 rows loaded, 257 rejected, reconciled |
| Cancel at batch 5, then resume | completed, reconciled |
| Throughput (SQLite, one thread) | about 55-67 k rows/s depending on batch size |

![Dashboard charts](outputs/charts/chart_before_after.png)

## Project layout

```text
agentic-mcp-security/
|-- src/agentic_mcp/
|   |-- host.py            # Host: sampling, elicitation, roots, approvals, kill switch
|   |-- security.py        # injection / schema / roots guards, signed checkpoints, audit
|   |-- orchestrator.py    # hybrid orchestration and error handling
|   |-- llm.py             # deterministic mock LLM + model preference selection
|   |-- servers/           # scanner, dependencies, infra, patcher, reporting, malicious (test double)
|   |-- migration/         # pipeline (state machine) and async Task manager
|   |-- diagrams.py, dashboard.py, cli.py, demo.py, jsonrpc.py
|-- sample_project/        # intentionally vulnerable target (app, requirements, Docker, Terraform)
|-- tests/                 # 23 tests
|-- scripts/generate_artifacts.py
|-- diagrams/  json_examples/  outputs/  docs/
|-- Dockerfile  Makefile  pyproject.toml  .github/workflows/ci.yml
```

## Testing

```bash
make test            # PYTHONPATH=src python -m pytest -q
```

23 tests: 8 security, 5 assessment (end-to-end, denial, plan rejection, emergency stop, interactive approver), 10 migration
(each failure type, dead-letter queue, idempotent replay, cancel/resume, tampered checkpoint, async task lifecycle and cancel).

## Deployment

| Option | Command |
|---|---|
| Local | `pip install -r requirements.txt && make demo` |
| Docker | `docker build -t agentic-mcp-security . && docker run --rm agentic-mcp-security` |
| CI | `.github/workflows/ci.yml` runs tests and the attack scenarios on every push |

| Environment / setting | Purpose |
|---|---|
| `MCP_CHECKPOINT_KEY` (use `--key`) | HMAC key for checkpoints. Keep it in a secret manager, never next to the file |
| `Host(url_allow_hosts=...)` | Allow-list for URL-mode elicitation |
| `Host(max_sampling_per_server=...)` | Per-server sampling budget |

The full deployment and operations guide is in `docs/Technical_Report.docx`.

## Going to production

1. **LLM**: implement `create_message(params) -> result` against your provider and pass it as `Host(llm=...)`. Keep the two human checkpoints.
2. **Transport**: servers are called in-process here; expose each as a stdio or Streamable HTTP MCP server using the official SDK. The handlers already speak JSON-RPC 2.0.
3. **CVE data**: replace the small curated `data/cve_db.json` with live OSV/NVD queries.
4. **Tickets and notifications**: connect the `reporting-ticketing` agent to your real tracker through OAuth (URL mode).
5. **Roots are advisory in the protocol**: also enforce them with OS sandboxing (containers, read-only mounts, seccomp).

## Limitations

The LLM is a mock, tickets are simulated, the CVE list is a curated sample, and servers run in one process.
The sample CVE data is indicative: verify against NVD/OSV before relying on it.
Auto-fixes cover five code patterns and dependency bumps; infrastructure changes are deliberately ticketed, not applied.

## Documentation

* `docs/Technical_Report.docx` - aims, design (all four tasks), security analysis, deployment and operations
* `docs/User_Guide.docx` - step-by-step guide for end users, with dashboard walkthrough
* `docs/blog_post_medium.md` - article for publication
* `json_examples/` - real captured JSON-RPC messages (sampling, elicitation, roots, checkpoint, async tasks)

## License

MIT (add a `LICENSE` file before publishing).
