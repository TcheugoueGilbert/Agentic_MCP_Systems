const L = require("./lib");
const { p, h1, h2, h3, bullets, numbered, code, table, img, callout } = L;

module.exports = function () {
  const c = [];
  // ---------------------------------------------------------------- contents
  c.push(L.h1("Contents"));
  c.push(...numbered([
    "Executive summary", "Aims and scope of the project", "System architecture",
    "Task 1 - Agentic capabilities deep dive (Sampling, Elicitation, Roots)", "Task 2 - Multi-agent system design",
    "Task 3 - Security and human-in-the-loop analysis", "Task 4 - Long-running workflows and error handling",
    "Results and dashboard", "Deployment and operations guide", "Testing and quality assurance",
    "Limitations and future work", "Conclusion and reflections", "References",
    "Appendix A - Annotated JSON examples"]));

  // ---------------------------------------------------------------- 1
  c.push(h1("1. Executive summary"));
  c.push(p("This project is a working reference implementation of an **agentic Model Context Protocol (MCP) system**. It goes beyond simple tool invocation: servers ask the language model for help (**Sampling**), ask the user structured questions in the middle of a workflow (**Elicitation**), stay inside the directories the user authorised (**Roots**), delegate to one another, and run long jobs as **asynchronous Tasks**. Throughout, a Host keeps a human meaningfully in control."));
  c.push(p("Two systems are built and tested end to end:"));
  c.push(...bullets([
    "**Automated security vulnerability assessment and remediation** - five specialised MCP servers (code scanner, dependency auditor, infrastructure reviewer, patch generator, reporting/ticketing) coordinated by a hybrid orchestrator.",
    "**Resilient data-migration pipeline** - a resumable, idempotent extract-transform-validate-load process with signed checkpoints, retry policies per failure type, a dead-letter queue and cooperative cancellation, exposed through the MCP Tasks pattern."]));
  c.push(p("Key results from the real runs captured in this report:"));
  c.push(...table(["Metric", "Result"], [
    ["Findings on the demo project", "21 (11 critical, 7 high, 3 medium) across code, dependencies and infrastructure"],
    ["Critical code and dependency issues fixed", "9, each approved by a human and **re-verified by a second agent**"],
    ["Human approvals during the run", "42 (1 plan, 30 sampling checkpoints, 11 elicitations); 181 JSON-RPC messages traced"],
    ["Attack scenarios", "5 of 5 neutralised and covered by automated tests"],
    ["Migration with 5 injected failures", "49,743 rows loaded, 257 invalid rows quarantined, source and target reconciled"],
    ["Cancel at batch 5 then resume", "completed and reconciled with no duplicate rows"],
    ["Automated tests", "23 passing"]], [3400, 6238], { firstColFill: true }));
  c.push(...callout("**How to read this document.** Sections 2-3 explain what the project is for and how it is built. Sections 4-7 follow the four tasks of the brief and contain the design reasoning, diagrams and JSON. Sections 8-10 present results and explain how to deploy and operate the system. The appendix collects annotated JSON messages."));

  // ---------------------------------------------------------------- 2
  c.push(h1("2. Aims and scope of the project"));
  c.push(h2("2.1 Problem statement"));
  c.push(p("Enterprises want AI agents that can inspect code, find vulnerabilities and propose fixes. The difficulty is not generating a patch; it is deciding **who is allowed to do what, and when a human must say yes**. An agent that can call an LLM, read files and write changes becomes a high-value target for prompt injection, credential phishing and boundary violations. The aim of this project is to show a design in which agentic power and human control grow together."));
  c.push(h2("2.2 Objectives"));
  c.push(...numbered([
    "Demonstrate the three advanced MCP client capabilities - Sampling, Elicitation, Roots - in running code, not only on paper.",
    "Design a multi-agent system with a justified orchestration pattern and explicit delegation rules.",
    "Analyse and **test** the security implications of agentic workflows (five attack scenarios).",
    "Implement human-in-the-loop control at three levels: pre-authorisation, mid-flight approval and emergency stop.",
    "Show how to make a multi-hour workflow resilient: checkpoints, idempotency, retries, progress and cancellation.",
    "Deliver everything reproducibly: one command to run, one command to test, generated diagrams and dashboard."]));
  c.push(h2("2.3 Scope and non-goals"));
  c.push(...table(["In scope", "Out of scope (documented as future work)"], [
    ["Protocol-faithful JSON-RPC messages for sampling, elicitation, roots, tools and tasks", "Real network transports (stdio / Streamable HTTP) - servers run in one process"],
    ["Deterministic mock LLM so results are reproducible offline", "Live LLM provider integration"],
    ["Scanning Python code, pinned dependencies, Dockerfile, compose and Terraform", "Other languages, SBOM formats, dynamic analysis"],
    ["Auto-fix of five critical code patterns and vulnerable dependency pins", "Auto-fix of infrastructure (deliberately ticketed)"],
    ["Simulated ticketing and notifications", "Real issue-tracker integration"]], [4819, 4819]));
  c.push(h2("2.4 Requirement traceability"));
  c.push(...table(["Brief requirement", "Where addressed", "Evidence in the repository"], [
    ["1A Sampling, flow, preferences, tools, example", "Section 4.1, Figure 2", "`host.py`, `llm.py`, `servers/patcher.py`, `json_examples/sampling_requests.json`"],
    ["1B Elicitation, URL mode, 3 use cases, schema", "Section 4.2", "`servers/reporting.py`, `security.py`, `json_examples/elicitation_schema.json`"],
    ["1C Roots, queries, notifications, example", "Section 4.3", "`servers/base.py` (GuardedFS), `json_examples/roots_example.json`"],
    ["2A 4-6 agents with tools, resources, capabilities", "Section 5.1, Figure 3", "`servers/*.py`, `json_examples/agent_tools.json`"],
    ["2B Orchestration pattern and justification", "Section 5.2, Figure 4", "`orchestrator.py`"],
    ["2C Workflow trace with JSON-RPC", "Section 5.3, Figure 5", "`outputs/assessment/trace.json` (181 messages)"],
    ["3A Five threat scenarios", "Section 6.1", "`tests/test_security.py`"],
    ["3B Human-in-the-loop framework and flowchart", "Section 6.2, Figure 6", "`host.py` (approvals, halt), `tests/test_assessment.py`"],
    ["4A Resilient pipeline, state machine, checkpoint", "Section 7.1, Figure 7", "`migration/pipeline.py`, `tests/test_migration.py`"],
    ["4B Async Tasks pattern", "Section 7.2", "`migration/tasks.py`, `json_examples/async_tasks.json`"]], [3300, 2300, 4038], { size: 17 }));

  // ---------------------------------------------------------------- 3
  c.push(h1("3. System architecture"));
  c.push(p("The system follows MCP's Host/Client/Server split. The **Host** is the trust boundary: it is the only component that reaches the LLM and the user. Servers are untrusted by default - even our own - because any server could be compromised or malicious."));
  c.push(...img("multi_agent_architecture", 625, "Multi-agent MCP architecture and trust boundary"));
  c.push(h2("3.1 Components"));
  c.push(...table(["Component", "Role", "Module"], [
    ["Host", "Mediates sampling, elicitation and roots; two-checkpoint sampling; approval gateway; audit log; kill switch; rate limits", "`host.py`"],
    ["Security guards", "Prompt-injection scan, secret-in-output scan, elicitation schema validator, URL allow-list, real-path roots guard, signed checkpoints", "`security.py`"],
    ["Orchestrator", "Plans the workflow, delegates to specialists, degrades gracefully, aggregates results", "`orchestrator.py`"],
    ["Mock LLM", "Deterministic completions, model selection from preferences, tool-use responses", "`llm.py`"],
    ["Five agents", "Scanner, dependency auditor, infra reviewer, patch generator, reporting/ticketing", "`servers/`"],
    ["Migration pipeline", "State machine, checkpoints, retries, idempotent loads, dead-letter queue", "`migration/pipeline.py`"],
    ["Task manager", "MCP async Tasks: create, get, result, cancel, notifications", "`migration/tasks.py`"],
    ["Visualisation", "Diagrams, charts and the HTML dashboard generated from real runs", "`diagrams.py`, `dashboard.py`"]], [1800, 6038, 1800], { firstColFill: true }));
  c.push(h2("3.2 Design principles"));
  c.push(...bullets([
    "**Least privilege** - servers see only the roots the user granted, and the assessment works on a copy of the project.",
    "**Human oversight proportional to risk** - read-only work is automatic; model calls get two checkpoints; writes need explicit consent.",
    "**Defence in depth** - protocol protections (user consent, schemas, roots) are backed by guards and tests, because roots and consent are only as strong as the client that enforces them.",
    "**Fail safe, degrade gracefully** - a denial or a failing agent defers work to a ticket; it never silently skips a risk.",
    "**Observable** - every JSON-RPC message and every decision is recorded (`trace.json`, `audit.jsonl`)."]));
  c.push(h2("3.3 Technology stack"));
  c.push(p("Python 3.10+ (standard library only for the core: `json`, `sqlite3`, `hmac`, `threading`), `matplotlib` for diagrams and charts, `pytest` for tests, `docker` and GitHub Actions for delivery. MCP features follow the 2025-11-25 specification, including URL-mode elicitation, sampling with tools and the experimental Tasks utility."));

  // ---------------------------------------------------------------- 4
  c.push(h1("4. Task 1 - Agentic capabilities deep dive"));
  c.push(h2("4.1 Part A - Sampling"));
  c.push(h3("What sampling is and why it is transformative"));
  c.push(p("Sampling lets an **MCP server ask the client to run an LLM completion** on its behalf through the `sampling/createMessage` request. The server sends messages, an optional system prompt, model preferences and limits; the client chooses the model, calls it and returns the result."));
  c.push(p("This reverses the usual direction of control and changes what a server can be:"));
  c.push(...bullets([
    "**Servers become intelligent** - a patch generator can reason about code without embedding a model or API key.",
    "**The client keeps control** - it decides the model, the cost, the data that leaves the machine, and whether the user approves.",
    "**Server-as-agent patterns** - combined with tools (below), a server can run its own reasoning loop while staying behind the Host's guards."]));
  c.push(h3("Complete sampling flow with both checkpoints"));
  c.push(...img("sampling_flow", 560, "Sampling flow with the two human-in-the-loop checkpoints"));
  c.push(p("Our Host implements the two checkpoints the specification recommends: the user can review (and refuse) the **prompt** before it reaches the LLM, and review the **completion** before the server sees it. Between them the Host runs mechanical guards: an injection scan on the request and a secret scan on the response. A refusal at either point returns the error `-1` (\"User rejected sampling request\"), which the calling agent treats as a normal outcome."));
  c.push(h3("Model preference system"));
  c.push(p("Servers cannot name a model they do not control, so MCP lets them express **preferences**: ordered `hints` (substring matches such as \"sonnet\") and three normalised priorities - `costPriority`, `speedPriority`, `intelligencePriority` (0 to 1). They are advisory; the client makes the final choice. `llm.select_model` implements the documented behaviour: hints first, then a weighted score across the priorities."));
  c.push(...table(["Request profile", "Preferences sent", "Model selected", "Why"], [
    ["Patch generation (patch-generator)", "hint `sonnet`; cost 0.3, speed 0.2, intelligence 0.9", "mock-sonnet", "A matching hint wins"],
    ["Executive summary (reporting)", "cost 0.8, speed 0.6, intelligence 0.3", "mock-haiku", "Cheap and fast score highest (1.38 vs 0.99 for sonnet)"],
    ["Deep triage (hypothetical)", "cost 0.1, speed 0.1, intelligence 1.0", "mock-opus", "Intelligence dominates (0.99 vs 0.86)"]], [2500, 3000, 1500, 2638]));
  c.push(h3("Sampling with tools (November 2025 enhancement)"));
  c.push(p("The 2025-11-25 specification lets a sampling request carry `tools` and a `toolChoice`. The LLM may answer with `stopReason: \"toolUse\"` and one or more `tool_use` blocks. The **server executes the tool** and sends a follow-up `sampling/createMessage` whose last message holds the `tool_result`. Repeating this turns a single completion into a bounded reasoning loop."));
  c.push(p("**Significance.** Before this change a server could only get one-shot text. Now it can run a ReAct-style loop - think, call a tool, observe, answer - while the client still owns the model, the budget and every approval. It also requires the client to declare the `sampling.tools` capability, so servers cannot assume it. In our system every loop iteration passes both checkpoints, and the loop is capped at three iterations to prevent runaway cost."));
  c.push(h3("Concrete scenario where sampling is essential"));
  c.push(p("**Hard-coded credential fix.** The scanner reports `API_KEY = \"...\"` in `app.py` (CWE-798). Deciding how to remove it depends on the code around it, the language and the project's conventions - exactly the judgement a rule engine lacks. The patch-generator therefore samples: it sends the **redacted** line (the secret is masked before it leaves the server), the model asks for the CWE guidance through the `lookup_cwe` tool, and then returns `API_KEY = os.environ[\"API_KEY\"]` plus the import to add. Without sampling the server would need its own model, its own key and its own approval flow; with sampling it needs none of those, and the user sees the prompt and the answer."));
  c.push(...code(`// Captured from the run (json_examples/sampling_requests.json), shortened
{ "jsonrpc": "2.0", "id": 8, "method": "sampling/createMessage",
  "params": {
    "messages": [ { "role": "user", "content": { "type": "text",
        "text": "{\\"rule\\":\\"PY-SECRET\\",\\"cwe\\":\\"CWE-798\\",\\"file\\":\\"app.py\\",\\"code\\":\\"API_KEY = \\\\\\"****\\\\\\"\\"}" } } ],
    "systemPrompt": "[task:patch] You are a secure-coding assistant. Reply with JSON only.",
    "modelPreferences": { "hints": [ { "name": "sonnet" } ],
        "costPriority": 0.3, "speedPriority": 0.2, "intelligencePriority": 0.9 },
    "maxTokens": 400,
    "tools": [ { "name": "lookup_cwe", "description": "Return the title and guidance of a CWE id",
                 "inputSchema": { "type": "object", "properties": { "cwe": { "type": "string" } } } } ],
    "toolChoice": { "mode": "auto" } } }
// Response 1: the model wants a tool
{ "jsonrpc": "2.0", "id": 8, "result": { "role": "assistant", "model": "mock-sonnet", "stopReason": "toolUse",
    "content": [ { "type": "tool_use", "id": "call_1", "name": "lookup_cwe", "input": { "cwe": "CWE-798" } } ] } }`));

  c.push(h2("4.2 Part B - Elicitation"));
  c.push(h3("What elicitation solves"));
  c.push(p("A tool call is normally one-shot: if a server lacks a parameter or needs a decision, its only options are to guess, to fail, or to return an incomplete result. **Elicitation** (`elicitation/create`) lets the server pause and ask the user for **structured input** described by a restricted JSON Schema, with three possible answers: `accept` (with content), `decline` or `cancel`. It matters for agentic workflows because real tasks contain decisions that cannot be known in advance, and because the request travels through the client, which can show the source, validate the data and refuse."));
  c.push(h3("Standard (form) elicitation versus URL mode"));
  c.push(...table(["Aspect", "Standard / form mode", "URL mode (2025-11-25)"], [
    ["Purpose", "Collect non-sensitive structured data in the client UI", "Send the user to a browser page for sensitive interactions"],
    ["Data path", "Answers travel back through the MCP client (visible to the client and Host)", "Data never passes through MCP; it goes straight to the third party"],
    ["Request", "`message` + `requestedSchema` (flat object of primitives and enums)", "`mode: \"url\"`, `url`, `elicitationId`, `message`"],
    ["Typical uses", "Project key, severity threshold, confirm a diff", "OAuth authorisation, payment, entering credentials"],
    ["Client duties", "Validate against schema, show the requesting server", "Show the full domain, require explicit consent, never pre-fetch or auto-open"],
    ["Meaning of `accept`", "The user supplied the content", "The user agreed to open the URL - not that the flow finished"],
    ["Our implementation", "`ticket form`, `apply this diff?`", "OAuth to the ticketing system, host allow-list, https only, no embedded credentials"]], [1700, 3969, 3969], { firstColFill: true }));
  c.push(h3("Three use cases where elicitation beats returning an incomplete result"));
  c.push(...numbered([
    "**Confirming a destructive change.** Before editing a file, the patch-generator shows the exact diff and asks apply/skip plus a backup option. Returning \"patch ready, please confirm\" would break the workflow and lose the context; elicitation keeps the agent's state and resumes immediately.",
    "**Missing parameters discovered late.** Creating tickets needs a project key, a minimum severity and a team that nobody knew at the start. Failing with \"missing project\" forces a full re-run; one elicitation fills the gap and continues.",
    "**Third-party authorisation.** The ticketing system needs OAuth. Asking for a token in a form would put a credential in the MCP channel; URL mode sends the user to the provider and the token never touches the client."]));
  c.push(h3("JSON Schema for a complex request"));
  c.push(p("The ticket-creation form combines free text, an enumeration, a boolean with a default and required fields. MCP restricts schemas to flat objects of primitives so clients can render them safely; our Host additionally **rejects any field whose name, title or description looks like a credential** (Scenario 2)."));
  c.push(...code(`{ "jsonrpc": "2.0", "id": 51, "method": "elicitation/create",
  "params": {
    "message": "9 findings are not fixed. Create tickets?",
    "requestedSchema": {
      "type": "object",
      "properties": {
        "project_key":   { "type": "string",  "title": "Ticket project key", "description": "e.g. SEC" },
        "min_severity":  { "type": "string",  "title": "Minimum severity", "enum": ["critical", "high", "medium"] },
        "assignee_team": { "type": "string",  "title": "Owning team" },
        "notify_channel":{ "type": "string",  "title": "Notification channel", "enum": ["#security", "#devops", "none"] },
        "include_snippets": { "type": "boolean", "title": "Include code snippets in tickets", "default": false }
      },
      "required": ["project_key", "min_severity"] } } }
// Answer
{ "jsonrpc": "2.0", "id": 51, "result": { "action": "accept",
    "content": { "project_key": "SEC", "min_severity": "high", "assignee_team": "AppSec",
                 "notify_channel": "#security", "include_snippets": false } } }`));

  c.push(h2("4.3 Part C - Roots"));
  c.push(h3("The problem roots solve"));
  c.push(p("A file-aware server needs to know **where it may work**. Hard-coding paths does not scale; granting whole-disk access is dangerous; asking the user on every file is unusable. **Roots** let the client declare, once, the directories (as `file://` URIs) that form the working boundary for the session."));
  c.push(h3("How a server queries and uses roots"));
  c.push(...numbered([
    "The client declares the `roots` capability (and `listChanged`) at initialisation.",
    "The server sends `roots/list` and receives `{ \"roots\": [ { \"uri\": \"file:///work/project\", \"name\": \"project\" } ] }`.",
    "Before every file operation the server resolves the path and checks that it lies under a root. Our `GuardedFS` uses real paths so `..` segments and symlinks cannot escape.",
    "Violations are refused and written to the audit log."]));
  c.push(h3("Roots change notifications"));
  c.push(p("When the user adds or removes a folder the client sends `notifications/roots/list_changed`. Servers must discard their cached list and call `roots/list` again. In our run the Host sent **5** notifications (one per server, when the plan was approved) and servers issued **4** `roots/list` queries - only servers that actually touched files asked."));
  c.push(h3("Example: a server respecting filesystem boundaries"));
  c.push(...code(`// servers/base.py - every file access in every agent goes through this guard
class GuardedFS:
    def _guard(self):                      # fresh roots after a list_changed notification
        return RootsGuard(self.server.get_roots())
    def read_text(self, path):
        return self._guard().check(path).read_text()

class RootsGuard:
    def check(self, path):
        real = Path(path).expanduser().resolve()      # defeats '..' and symlinks
        for root in self.roots:
            if real == root or root in real.parents:
                return real
        raise BoundaryViolation(f"{real} is outside the authorised roots")`));
  c.push(...callout("**Important caveat.** The protocol treats roots as *informational*: a malicious server can ignore them. Roots therefore protect against mistakes and well-behaved servers; against hostile ones the Host must also enforce boundaries (here: path guard) and the operating system should sandbox the process (containers, read-only mounts)."));

  // ---------------------------------------------------------------- 5
  c.push(h1("5. Task 2 - Multi-agent system design"));
  c.push(p("**Scenario:** an automated security vulnerability assessment and remediation service that scans code, analyses dependencies for known CVEs, reviews infrastructure configuration, generates fixes, writes reports and coordinates with ticketing and notification systems."));
  c.push(h2("5.1 Part A - Agent decomposition"));
  c.push(p("Five specialised servers, each with one responsibility boundary. All four required properties are met: at least one agent uses Sampling (patch-generator, reporting-ticketing), at least one uses Elicitation for user confirmation (patch-generator, reporting-ticketing), and at least one uses Roots for boundary control (all four file-touching agents)."));
  c.push(...table(["Agent", "Responsibility boundary", "Tools", "Resources", "Capabilities", "Delegates"], [
    ["vuln-scanner", "Static analysis of source code only; never modifies files", "`scan_codebase(path)`", "`scan://findings`", "Roots", "No"],
    ["dependency-auditor", "Matches pinned dependencies against a CVE table", "`audit_dependencies(path)`", "`cve://database`", "Roots", "No"],
    ["infra-reviewer", "Reviews Dockerfile, compose and Terraform; read-only", "`review_infrastructure(path)`", "-", "Roots", "No"],
    ["patch-generator", "Creates and applies fixes after confirmation", "`propose_patch`, `propose_dependency_fix`, `apply_patch`", "-", "Sampling (with tools), Elicitation, Roots", "Yes: scanner and auditor to verify its own fix"],
    ["reporting-ticketing", "Executive summary, tickets, notifications", "`generate_report`, `create_tickets`", "-", "Sampling, Elicitation (form + URL)", "No"]], [1250, 2150, 1750, 1100, 1688, 1700], { size: 16, firstColFill: true }));
  c.push(p("**Why this split?** Analysis agents are read-only and parallelisable, so a failure there cannot change anything. All write power sits in one agent whose every action is confirmed. Reporting is separate so that it can still run, with partial data, when an analysis agent fails. The `json_examples/agent_tools.json` file contains the full `tools/list` definitions."));
  c.push(h2("5.2 Part B - Orchestration pattern"));
  c.push(...img("orchestration_pattern", 600, "Hybrid orchestration pattern and delegation rules"));
  c.push(p("**Choice: hybrid.** A host-side orchestrator plans and delegates (Orchestrator-Specialist); each specialist can use sampling for local, bounded intelligence (Server-as-Agent)."));
  c.push(...table(["Criterion", "Orchestrator-Specialist", "Server-as-Agent", "Hybrid (chosen)"], [
    ["Control and safety decisions", "Centralised, easy to audit", "Spread across servers", "Centralised planning, local reasoning"],
    ["Where the intelligence lives", "One LLM context sees everything", "Each server reasons alone", "Planner global, specialists local"],
    ["Prompt size and cost", "Grows with every finding", "Small per server", "Specialists use small prompts"],
    ["Blast radius of a bad server", "Orchestrator can validate every result", "Servers influence each other", "Host mediates every message"],
    ["HITL clarity", "One place to ask the user", "Many sources of requests", "Every request still passes the Host"],
    ["Complexity", "Low", "High", "Medium"]], [2300, 2450, 2450, 2438], { size: 17, firstColFill: true }));
  c.push(h3("How the orchestrator makes delegation decisions"));
  c.push(...numbered([
    "**Plan** from the request: scanning verbs add the three analysis agents; \"fix\" or \"patch\" adds remediation (`llm.plan`).",
    "**Gate** the plan with the user (pre-authorisation) and set the roots.",
    "**Fan out** read-only analysis to the three agents; a failing agent is retried once and then recorded as degraded coverage.",
    "**Triage** by severity and category. Only CRITICAL findings in code or dependencies are auto-remediated (maximum 10 per run); everything else becomes a ticket candidate. Infrastructure is never auto-fixed.",
    "**Remediate** each finding with patch-generator; a denial or guard block defers that finding and the loop continues.",
    "**Report and ticket** the residual risk, even if some earlier step was degraded."]));
  c.push(h2("5.3 Part C - Complete workflow trace"));
  c.push(...img("workflow_trace", 600, "Complete workflow trace for: Scan my project for security issues and fix critical vulnerabilities"));
  c.push(...table(["#", "Step", "What happens", "Human checkpoint"], [
    ["1", "Request received by Host", "The user's sentence is logged; the planner proposes the steps", "-"],
    ["2", "Agents invoked first", "After approval: vuln-scanner, dependency-auditor, infra-reviewer via `tools/call`", "Plan and scope approval (level 1)"],
    ["3", "Sampling requests", "patch-generator asks the LLM for each of 7 critical code fixes (14 requests with tool round-trip) and reporting asks for a summary (15 total)", "Prompt review and completion review, each time (30)"],
    ["4", "Elicitation requests", "9 \"apply this diff?\" forms, one URL-mode OAuth, one ticket form (11 total)", "Every elicitation"],
    ["5", "Roots queries and boundary checks", "`roots/list` by each file-touching agent; every path checked against the real-path guard", "Roots set by the approved plan"],
    ["6", "Inter-agent delegation", "After each applied fix, patch-generator delegates a re-scan to vuln-scanner or dependency-auditor", "-"],
    ["7", "Human approval checkpoints", "42 approvals in this run; any denial defers the finding", "See section 6.2"],
    ["8", "Final report", "Summary by sampling, tickets for residual findings, `result.json`, `trace.json`, `audit.jsonl`, dashboard", "Summary completion review"]], [450, 2100, 4538, 2550], { size: 17 }));
  c.push(h3("Key JSON-RPC messages"));
  c.push(...code(`// Step 2 - orchestrator calls an agent
{ "jsonrpc": "2.0", "id": 21, "method": "tools/call",
  "params": { "name": "scan_codebase", "arguments": { "path": "/work/workspace" } } }

// Step 5 - the agent asks the client for its boundary
{ "jsonrpc": "2.0", "id": 22, "method": "roots/list" }
{ "jsonrpc": "2.0", "id": 22, "result": { "roots": [ { "uri": "file:///work/workspace", "name": "project" } ] } }

// Step 4 - confirmation before writing (elicitation)
{ "jsonrpc": "2.0", "id": 40, "method": "elicitation/create",
  "params": { "message": "Apply fix in app.py:17?\\n- cur.execute(\\"SELECT ... '%s'\\" % username)\\n+ cur.execute(\\"SELECT ... ?\\", (username,))",
    "requestedSchema": { "type": "object", "properties": {
        "decision": { "type": "string", "title": "Decision", "enum": ["apply", "skip"] },
        "create_backup": { "type": "boolean", "title": "Keep a .bak backup of the file", "default": true } },
      "required": ["decision"] } } }`));
  c.push(h3("Error handling at critical points"));
  c.push(...table(["Critical point", "Failure", "Handling"], [
    ["Plan approval", "User declines", "Workflow ends as `not_authorised`; no tool is called (tested)"],
    ["Analysis agent call", "Exception or error result", "One retry, then step marked degraded; report states reduced coverage"],
    ["Sampling", "User rejects, guard blocks, rate limit", "Error `-1` or `-32001`; finding deferred to a ticket; loop continues"],
    ["apply_patch", "File changed since scan (stale)", "Line is re-located by content; if absent, status `stale` and no write"],
    ["Verification", "Re-scan still reports the issue", "`verified: false` is recorded and shown in the report"],
    ["Emergency stop", "User halts mid-flight", "Next Host action raises; orchestrator returns `halted` with findings so far (tested)"]], [2100, 2700, 4838], { size: 17 }));
  return c;
};
