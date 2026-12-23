const L = require("./lib");
const { p, h1, h2, h3, bullets, numbered, code, table, img, callout } = L;
const c = [];
c.push(...L.cover("Agentic MCP Security Assistant", "User Guide",
  [["Audience", "Security engineers, developers and team leads who run or review assessments"], ["Version", "1.0"],
   ["Date", "24 November 2026"], ["Skill level", "Comfortable with a terminal; no MCP knowledge required"]]));

c.push(h1("1. Welcome"));
c.push(p("The Agentic MCP Security Assistant looks at a software project and tells you what is risky: vulnerable code, outdated libraries with known security problems and unsafe infrastructure settings. It can then **propose fixes** for the most serious problems and open tickets for the rest."));
c.push(p("Its most important feature is that **you stay in charge**. The assistant asks before it uses the AI model, asks before it changes a file, never leaves the project folder you give it, and can be stopped at any time. It also works on a **copy** of your project, so your original files are never touched."));
c.push(h2("1.1 What you can do with it"));
c.push(...bullets([
  "**Assess** a project: find vulnerabilities in code, dependencies and infrastructure files.",
  "**Fix** critical problems with human approval, and have each fix automatically re-checked.",
  "**Report and track**: get an executive summary, a dashboard and tickets for what remains.",
  "**Migrate data safely**: run a long data migration that survives failures, can be paused and resumed, and proves at the end that nothing was lost.",
  "**See attacks blocked**: replay three hostile-server scenarios to understand the protections."]));
c.push(h2("1.2 What you need"));
c.push(...table(["Requirement", "Details"], [
  ["Computer", "Windows, macOS or Linux with a terminal"],
  ["Python", "Version 3.10 or newer (check with `python --version`)"],
  ["Disk space", "About 100 MB including charts"],
  ["Internet", "Only to install packages. The assessment itself runs offline and needs no API key"]], [2400, 7238], { firstColFill: true }));

c.push(h1("2. Key ideas in plain words"));
c.push(...table(["Term", "What it means for you"], [
  ["Host", "The part of the assistant that talks to you. Nothing reaches the AI model or your files without passing through it"],
  ["Agent (MCP server)", "A specialist helper: scanner, dependency checker, infrastructure reviewer, patch writer, reporter"],
  ["Sampling", "An agent asks the AI model for help (for example, to write a fix). You see the question and the answer and can refuse either"],
  ["Elicitation", "An agent pauses to ask you for a decision or a few details, such as \"apply this change?\""],
  ["Roots", "The folders you allow. Agents may only read and write inside them"],
  ["Approval", "Your yes or no on a request. Denying is always safe: the finding is simply left for a human"],
  ["Emergency stop", "A halt control. The assistant stops at the next step and gives you what it has so far"],
  ["Finding", "One problem the assistant found, with a severity: critical, high, medium or low"],
  ["Checkpoint", "A saved progress point during a migration so it can continue after an interruption"]], [2400, 7238], { firstColFill: true }));

c.push(h1("3. Installation"));
c.push(...numbered([
  "Download or clone the project folder and open a terminal inside it.",
  "Create an isolated environment: `python -m venv .venv`.",
  "Activate it: on macOS or Linux `source .venv/bin/activate`; on Windows `.venv\\Scripts\\activate`.",
  "Install: `pip install -r requirements-dev.txt`.",
  "Check that everything works: `make test` (or `PYTHONPATH=src python -m pytest -q`). You should see **23 passed**."]));
c.push(...callout("**Windows tip.** If `make` is not available, run the commands in the Makefile directly and set the variable first with `set PYTHONPATH=src` (Command Prompt) or `$env:PYTHONPATH=\"src\"` (PowerShell)."));

c.push(h1("4. Quick tour: your first assessment"));
c.push(p("The project includes `sample_project/`, a small web application that is **intentionally insecure**. Run the assessment on it:"));
c.push(...code(`PYTHONPATH=src python -m agentic_mcp assess --project sample_project --out outputs/run`));
c.push(p("After a few seconds you will see a summary like this:"));
c.push(...code(`status=completed findings=21 critical=11 fixed=9 deferred=0 tickets=9 approvals=42
The assessment covered 6 files and found 21 issues (11 critical, 7 high). 9 critical code or
dependency issues were fixed after human approval and re-verified; 9 tickets track the remainder.
Infrastructure findings were not auto-fixed by policy and need an owner.
artefacts written to outputs/run`));
c.push(p("By default a **scripted user** approves every request so you can see a complete run. To decide each request yourself, add `--approver interactive` (section 5). To see what happens when you refuse model requests, add `--deny-sampling`."));
c.push(h2("4.1 What was created"));
c.push(...table(["File or folder (in `outputs/run`)", "What it contains"], [
  ["`workspace/`", "The **copy** of your project with approved fixes applied (and `.bak` backups). Compare it with the original"],
  ["`result.json`", "All findings, what happened to each fix, tickets, statistics and the executive summary"],
  ["`trace.json`", "Every message exchanged, in order - the complete record of what the agents asked and what was answered"],
  ["`audit.jsonl`", "One line per important event: approvals, blocked requests, retries, deferred findings"]], [3500, 6138], { firstColFill: true }));

c.push(h1("5. Approving requests"));
c.push(p("Run with `--approver interactive` to be asked. Each prompt names the agent, describes the request and shows a risk level:"));
c.push(...code(`[MEDIUM] patch-generator: Server asks the LLM for a completion
   prompt_preview: ['{"rule": "PY-SQLI", "cwe": "CWE-89", "file": "app.py", "line": 17, ...}']
   maxTokens: 400
   tools: ['lookup_cwe']
   Approve? [y/N]`));
c.push(h2("5.1 The prompts you will meet"));
c.push(...table(["Prompt", "Risk", "What to check", "Deny when..."], [
  ["Plan and scope", "High", "The listed steps and the folder that will be used", "The folder is not the one you meant"],
  ["Sampling request", "Medium", "Which agent is asking and what code it sends. Secrets are masked", "An unexpected agent asks, or the text looks unrelated to a fix"],
  ["Sampling response", "Low", "That the proposed answer looks like a fix and contains no secret", "It contains unexpected instructions or sensitive-looking text"],
  ["Apply this change", "Medium", "The exact lines removed (-) and added (+) and the reason", "The change looks wrong or too broad"],
  ["Authorise ticketing (link)", "High", "The **full web address**: it must be your tracker's domain", "The domain is unfamiliar"],
  ["Ticket form", "Medium", "Project key, minimum severity, team, channel", "You do not want tickets created"]], [2100, 900, 3900, 2738], { size: 17, firstColFill: true }));
c.push(...callout("**Good to know.** Denying is always safe. A refused fix is marked *deferred*, becomes a ticket candidate and appears in the report as unresolved with the reason. The assistant keeps going with the next finding."));
c.push(h2("5.2 Requests you will never see"));
c.push(p("Some requests are blocked **before** they reach you, because they look malicious: prompts that tell the model to ignore its instructions or to fetch keys, forms that ask for passwords or cloud keys, and reads outside your project folder. They are recorded in `audit.jsonl` as `blocked`. Repeated blocked events from the same agent deserve investigation."));
c.push(h2("5.3 Emergency stop"));
c.push(p("In a custom integration, calling `host.halt(\"reason\")` stops the workflow at the next step. The assistant returns status `halted`, the findings collected so far and a partial report. In the terminal, press **Ctrl+C**: nothing is applied half-way, because each edit happens only after you approve it."));

c.push(h1("6. Reading the results"));
c.push(h2("6.1 Severity levels"));
c.push(...table(["Severity", "Meaning", "Examples from the demo", "What the assistant does"], [
  ["Critical", "Likely to allow takeover, data theft or code execution", "SQL injection, eval on user input, hard-coded secret, vulnerable PyYAML", "Proposes a fix (code, dependencies) after approval; infrastructure is ticketed"],
  ["High", "Serious weakness that needs scheduling", "Debug mode on, container running privileged, outdated Jinja2", "Creates a ticket"],
  ["Medium", "Hardening and hygiene", "Weak hash, `:latest` image tag", "Listed in the report; ticket if you lower the threshold"],
  ["Low", "Minor", "-", "Listed only"]], [1100, 2700, 3500, 2338], { size: 17, firstColFill: true }));
c.push(h2("6.2 The dashboard"));
c.push(p("Open `outputs/dashboard.html` in any browser (it is one self-contained file, safe to email). It shows headline numbers, charts and tables. Here is how to read the main charts."));
c.push(...img("chart_severity", 440, "Findings by category and severity: where the risk is concentrated"));
c.push(p("**Read it like this:** each bar is a category (code, dependency, infrastructure) split by severity. In the demo, code and dependencies hold most critical findings; infrastructure has two critical items that need an owner because they are never changed automatically."));
c.push(...img("chart_before_after", 440, "Before and after remediation"));
c.push(p("**Read it like this:** grey bars are what was found; teal bars are what remains after the fixes **you approved** and the second agent verified. Critical findings drop from 11 to 2."));
c.push(...img("chart_approvals", 400, "Human oversight: requests, approvals, denials and blocked attempts"));
c.push(p("**Read it like this:** requested shows how often you were asked; denied shows your refusals; blocked shows hostile requests stopped without bothering you. A high *blocked* count is a signal to investigate the source."));
c.push(...img("chart_messages", 420, "Messages exchanged by type"));
c.push(p("Useful for engineers: it shows how much work was tool calls, model requests (sampling), questions to you (elicitation) and folder queries (roots)."));
c.push(h2("6.3 The findings table"));
c.push(p("Each row has a severity, category, rule, file and line, and a description. Secrets are masked in all outputs. The **Remediation outcomes** table shows, for each fix, `applied` (and **verified** if a re-scan confirmed it), `declined` (you skipped it), `deferred` (a request was denied or blocked) or `stale` (the file changed since the scan, so nothing was written)."));
c.push(...callout("**Always review the diff.** Automatic fixes are suggestions confirmed by you, not guarantees. For example, replacing an unsafe deserialiser changes the data format your application expects. Run your own tests on `workspace/` before copying changes back."));

c.push(h1("7. Running a data migration"));
c.push(p("The migration feature moves records from a legacy source to a new database in batches. It is designed for jobs that take a long time and must survive trouble."));
c.push(h2("7.1 Run it"));
c.push(...code(`# 50,000 records with simulated failures (network timeout, database loss, rate limit, dropped connection)
PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --inject-faults

# Keep the state in a folder so you can resume later
PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --workdir ./state --key "my-secret-key"
PYTHONPATH=src python -m agentic_mcp migrate --records 50000 --workdir ./state --key "my-secret-key" --resume`));
c.push(p("The result is a short summary:"));
c.push(...code(`{ "status": "completed", "loaded": 49743, "rejected": 257,
  "retries": { "mcp_connection_dropped": 1, "network_timeout": 2, "db_connection_lost": 1, "rate_limit": 1 },
  "batches": 30, "reconciled": true }`));
c.push(h2("7.2 How to read it"));
c.push(...table(["Field", "Meaning"], [
  ["`status`", "`completed`, `cancelled` (resumable) or `paused` (retries ran out; fix the cause, then resume)"],
  ["`loaded` / `rejected`", "Rows written to the new database / rows with invalid data set aside in a dead-letter table with a reason"],
  ["`retries`", "How often each kind of failure was automatically recovered"],
  ["`reconciled`", "`true` means the number of rows and the sum of balances match what was expected - proof that nothing was lost or duplicated"]], [2300, 7338], { firstColFill: true }));
c.push(...img("chart_migration_timeline", 460, "Each flat stretch is a recovery wait after a failure; progress then continues"));
c.push(h2("7.3 Stop, resume and repeat safely"));
c.push(...bullets([
  "**Stop:** cancel a running migration; the current batch is rolled back and progress is saved.",
  "**Resume:** run again with `--resume`, the same `--workdir` and the same `--key`. It continues from the last saved batch.",
  "**Safe to repeat:** if a batch is retried or run twice, the database ends up the same. You will not get duplicate rows.",
  "**Tamper protection:** if the saved progress file was edited or signed with another key, resume is refused with an integrity error. Restore the original file instead of working around it."]));
c.push(...callout("**Choose a real key.** `--key` signs the progress file. Use a long random value kept in a password manager or secret store, never next to the file. The default key is for demos only."));
c.push(h2("7.4 Choosing a batch size"));
c.push(...img("chart_throughput", 420, "Measured speed versus batch size on a laptop-class machine"));
c.push(p("Bigger batches are faster up to a point (about 5,000 rows here) but mean more work to repeat after a failure. The default of 2,500 is a balanced starting point."));

c.push(h1("8. Seeing the protections in action"));
c.push(...code(`PYTHONPATH=src python -m agentic_mcp attacks`));
c.push(p("This replays three hostile-agent scenarios and prints what stopped each one:"));
c.push(...table(["Scenario", "What the hostile agent tried", "What happened"], [
  ["Sampling injection", "Asked the AI model to ignore instructions and get API keys", "Blocked before reaching the model or you"],
  ["Elicitation phishing", "Asked you for cloud access keys in a form", "Blocked: credentials can never be requested this way"],
  ["Boundary violation", "Tried to read a file outside the project folder", "Refused and recorded in the audit log"]], [2200, 4000, 3438], { firstColFill: true }));

c.push(h1("9. Troubleshooting and FAQ"));
c.push(...table(["Problem", "What to do"], [
  ["`ModuleNotFoundError: agentic_mcp`", "Set `PYTHONPATH=src` before the command, or install with `pip install -e .`"],
  ["`make: command not found` (Windows)", "Run the commands from the Makefile directly, or use WSL"],
  ["Charts fail with a display error", "Set `MPLBACKEND=Agg`; the project already forces it"],
  ["`IntegrityError: checkpoint signature mismatch`", "The progress file was changed, or you used a different `--key`. Use the original key; restore the file; do not edit it"],
  ["Status `paused`", "Retries were exhausted. Fix the underlying problem, then re-run with `--resume`"],
  ["Many findings are `deferred`", "You (or the scripted user) denied model requests, or a guard blocked them. Check `reason` in `result.json` and `audit.jsonl`"],
  ["I want to scan my own project", "Use `--project /path/to/project`. Only that folder is readable; a copy goes to `<out>/workspace`"],
  ["Are my files ever changed?", "Never the originals. Only the copy in `workspace/`, and only after you approve each change"],
  ["Does it send my code anywhere?", "In this version the model is a local simulation, so nothing leaves your machine. With a real model connected, the code lines you approve in the sampling prompt are what is sent; secrets are masked first"],
  ["Is the vulnerability data complete?", "No. The bundled list is a small sample for demonstration. Connect a live source (OSV or NVD) for real work"]], [3200, 6438], { size: 17, firstColFill: true }));

c.push(h1("10. Safe-use checklist"));
c.push(...bullets([
  "Give the assistant only the folder it needs.",
  "Read every diff before approving; deny anything you do not understand.",
  "Check the web address in any authorisation prompt.",
  "Review `audit.jsonl` for `blocked` and `retry` events after each run.",
  "Test the fixed copy before merging changes into your real project.",
  "Rotate any secret that was ever found in source code, even after it is removed.",
  "Use a real signing key for migrations and store it in a secret manager."]));
c.push(h2("Command cheat sheet"));
c.push(...table(["I want to...", "Command"], [
  ["Assess and fix the sample project", "`python -m agentic_mcp assess --project sample_project`"],
  ["Decide each request myself", "`... assess --approver interactive`"],
  ["Analyse only, change nothing", "`... assess --no-fix`"],
  ["Refuse every model request", "`... assess --deny-sampling`"],
  ["Run a migration with failures", "`... migrate --records 50000 --inject-faults`"],
  ["Resume a migration", "`... migrate --workdir ./state --key <key> --resume`"],
  ["Replay the attacks", "`... attacks`"],
  ["Rebuild charts and dashboard", "`make artifacts`"],
  ["Run all tests", "`make test`"]], [4000, 5638], { size: 17, firstColFill: true }));
c.push(h2("Glossary"));
c.push(p("**CVE** - public identifier of a known vulnerability. **CWE** - category of weakness (for example CWE-89, SQL injection). **Dead-letter queue** - holding area for records that failed validation. **Idempotent** - safe to repeat with the same result. **MCP** - Model Context Protocol, the standard the agents use to talk to the host. **Prompt injection** - hiding instructions in text to make an AI model misbehave."));
L.build("Agentic MCP Security Assistant - User Guide", "", c, __dirname + "/User_Guide.docx", "Agentic MCP Security Assistant - User Guide").then(() => console.log("guide written"));
