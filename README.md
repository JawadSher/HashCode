<div align="center">

<h1 align="center"><img src="assets/hashcode-logo-transparent.svg" alt="HashCode Logo" width="600"/></h1>


<p align="center"><strong>A terminal-first AI software engineer powered by Python, LangGraph, Groq, and Tavily</strong></p>

[![Python](https://img.shields.io/badge/Python-3.14+-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agent_Workflow-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![Groq](https://img.shields.io/badge/Groq-openai%2Fgpt--oss--120b-F55036)](https://groq.com/)
[![Tavily](https://img.shields.io/badge/Tavily-Web_Research-4A90E2)](https://tavily.com/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Black](https://img.shields.io/badge/Code%20Style-Black-000000.svg)](https://black.readthedocs.io/)

Analyze codebases, investigate errors, propose targeted fixes, apply approved changes, and validate results—all from your terminal.

</div>

---

## Overview

**HashCode** is an interactive, tool-using coding assistant built with LangGraph. It distinguishes casual conversation from project work before spending tokens on analysis: greetings, small talk, acknowledgements, capability questions, and general questions with no project reference are answered directly in one lightweight LLM request — no project discovery, approval prompt, or tool loop. Project directories, source files, tracebacks, and natural-language coding requests then follow a controlled investigation workflow:

1. Routes the request locally (`conversation` vs `project`) without an LLM call or project scan.
2. Classifies project input (directory, file, error, or bug request).
3. Inspects only the relevant project files and configuration.
4. Traces reported errors and searches for root causes.
5. Reads the complete target file, including other defects in the same file.
6. Optionally performs bounded Tavily web research only when explicitly enabled (`CODING_AGENT_ERROR_RESEARCH=1`); results are labeled untrusted with source URLs, passed into the dynamic loop, and research failures never block execution.
7. Runs the dynamic tool-calling runtime: the LLM proposes tool calls, the runtime validates arguments, applies permissions/approvals, executes authorized tools, and feeds results back until the model finishes or a safeguard stops the loop. A completed answer with no file changes is reported directly; a safeguard stop (step limit, doom loop, cancellation, or failure) is reported directly, or validated first when changes were already applied, without falling back to the classic proposal path. The classic proposal path runs only when the loop is skipped/pending or a non-Build loop completes without a substantive final answer.
8. Streams a proposed solution to the terminal.
9. Requests one run-level modification approval (Build mode project requests only).
10. Applies structured, targeted edits with syntax validation and backups.
11. Runs relevant syntax checks, tests, or direct Python execution.
12. Retries only when validation fails and stops at the configured limit.
13. Produces a concise final report.

> The agent must never modify files or execute destructive commands without developer approval.

---

## Highlights

- LangGraph-based stateful workflow with checkpointing
- Opt-in persistent sessions backed by a standard-library SQLite checkpoint store: `--session <id>`, `--new-session`, `--list-sessions`, and `--delete-session` preserve session-scoped context and the change journal across restarts and resume interrupted graph runs
- Installable Windows CLI (`hashcode` from the `hashcode-cli` package) with a one-command PowerShell installer, isolated `uv` tool environment, no administrator rights, and no repository clone
- Guided first-time API setup (`hashcode setup`) that validates and stores keys in a private per-user configuration file without printing them
- Built-in `hashcode update` (including version pinning) and `hashcode uninstall` commands that preserve user configuration unless explicitly asked to remove it
- Intent-aware routing: casual conversation (`hi`, `how are you?`, `thanks`, capability questions, general questions with no project reference) is answered directly without project discovery, approval prompts, or tool calls
- Direct answer completion: when the dynamic loop answers without changing files, the answer is reported without extra proposal/approval LLM calls
- Streaming Groq responses in the terminal
- Structured append-only JSONL event log (`events.jsonl`) with session/run attribution for tool calls, permission decisions, approvals, and task boundaries; no prompt/response transcript file is written
- One-time human approval per run
- Centralized permission and approval engine (`permissions/`: `allow` / `ask` / `deny` decisions, `ask` / `auto` / `readonly` modes, configurable rules, secret-file and protected-path denials, saved rules, session approvals)
- Agent modes (`build` / `plan` / `explore` / `review`) enforced in the permission engine and runtime, with mode-specific tool surfaces and read-only restrictions
- Centralized tool registry with JSON schemas, permission categories, risk classifications, and functional tool groups for all 29 tools
- Dynamic LLM tool-loop with schema validation, permission gating, and metadata-derived per-mode tool surfaces (Build offers 23 safe read/edit/validation tools; destructive, deletion, and web tools stay unoffered by default)
- Bounded, versioned read-through evidence cache for allowlisted read-only tool results, with fingerprint validation, path/workspace invalidation, evidence references/versions, and content-free cache events
- Evidence-preserving, hard-bounded context compaction with structured JSON tool-result truncation, continuation hints, protected-fact/evidence-reference summaries, and content-free compaction metadata
- Result- and version-aware runtime safeguards: step/call limits, early collapse of repeated failing/denied calls with guidance, bounded alternating-cycle and doom-loop detection, output truncation, and segmented ordered parallel read-only calls with sequential barriers for writes, commands, approvals, denials, and invalid calls
- Project discovery (languages, frameworks, package managers, important directories, test/build commands, Git status)
- Relevant-code retrieval (symbol search, small code sections, imports/local dependencies) instead of dumping the project
- Project instructions (`AGENTS.md` / `CLAUDE.md` / `README.md`) and `@file` mentions in context
- Token-budgeted context assembly with conversation compaction, tool-output management, and bounded classic proposal/operation-generation prompts
- Automatic investigation of the complete target file
- Strict approved-project path boundaries, including traversal and symlink/junction escape prevention
- Targeted text, line, insertion, and file creation operations
- Runtime-derived approval stages for create, edit, insert, replace, and delete operations, with diff/preview and registry/permission-derived reasons (model-supplied stage/reason metadata is ignored)
- Pre-write and post-write syntax validation with byte-exact restore on failure
- Encoding/BOM and line-ending preservation for edits
- Automatic numbered backup creation before edits
- Session-scoped change journal with conflict-aware reverse rollback
- Read-only Git status/diff/log tools plus approval-gated, session-verified `git_restore`
- Structured verification lifecycle (inspect, diff, syntax, tests, lint) with bounded recovery and an evidence-based final report
- Python formatting with Black
- Optional C/C++ syntax and formatting support
- Controlled retry limit
- Context-efficient project and file exploration
- Explicit final report with files, tests, and validation status

---

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python 3.14+ |
| Agent orchestration | LangGraph |
| Language model | Groq `openai/gpt-oss-120b` |
| Web research | Tavily |
| Environment variables | python-dotenv |
| Python formatter | Black |
| Package/build tool | uv |
| State model | Pydantic |

### Tags

`python` `ai-agent` `langgraph` `groq` `tavily` `llm` `coding-assistant` `developer-tools` `human-in-the-loop` `terminal-cli` `black-formatter`

---

## Architecture

Full architecture documentation with diagrams and extension guides lives in [docs/architecture.md](docs/architecture.md).

```mermaid
flowchart TD
    A[User Input] --> IR{Local Intent Router}
    IR -->|Conversation| DR[Direct Response]
    DR --> R[Final Report]
    IR -->|Project request| B[Analyze Request]
    B --> C[Inspect Project]
    C -->|error input| D[Investigate Error]
    D --> E{Opt-in research enabled?}
    E -->|Yes| F[Tavily Research]
    E -->|No by default| G[Agent Tool-Loop]
    F --> G
    C -->|request| G
    G -->|Changes applied or safeguard stop with changes| L[Validate Changes]
    G -->|Completed answer, blocked, failed, or stop without changes| R
    G -->|Loop skipped or pending| H[Propose Solution]
    H --> RA[Run-Level Approval]
    RA -->|Approved| J[Apply Targeted Changes]
    RA -->|Rejected| R
    J --> L[Validate Changes]
    L -->|Passed| R
    L -->|Failed, Build retries remain| G
    L -->|Failed, non-Build retries remain| H
    L -->|Retry limit reached| R
```

### LangGraph State

The agent maintains state across nodes for:

- User request and project directory
- Request intent (`conversation` / `project`) and direct-response text
- Current file and error message
- Root cause and relevant source
- Dependency and configuration information
- Optional bounded Tavily research results (untrusted external content with source URLs)
- Proposed changes
- Run-level approval status
- Modified files
- Test and validation results
- Retry count and execution status
- Agent tool-loop findings and step count
- Permission mode, agent mode, and session allowlist
- Project profile (languages, frameworks, package managers, commands, Git status)
- Project instructions and `@mentioned` files
- Retrieved relevant code, inspected files, context token estimate, and compaction count
- Verification evidence, test/lint status, and created/rejected/skipped operation tracking

### Orchestration and Ownership

LangGraph remains the high-level workflow orchestrator. The dynamic LLM tool-calling loop is one runtime component invoked from one graph node, not a second workflow implemented beside the graph.

| Concern | Single owner |
|---|---|
| Workflow state transitions and routing | `graph/` (`builder.py`, `edges.py`, `nodes.py`) |
| LLM ↔ tool conversation loop | `runtime/agent_loop.py` |
| Tool-call validation, permission/approval gating, execution | `runtime/tool_executor.py` |
| Tool implementations and result envelopes | `tools/` through `ToolRegistry.execute` |
| Applying an approved batch of edit operations | `graph/nodes.apply_changes` (same registry) |

The runtime has no dependency on LangGraph or on the graph package. The graph's only entry into the runtime is `nodes.agent_loop`, which calls `run_agent_loop` once and maps its structured result onto `AgentState`. The classic proposal/approval path is not a second LLM loop: it applies an already-approved, deterministic list of operations. `tests/test_architecture.py` enforces these boundaries.

---

## Project Structure

```text
coding-agent/
├── main.py
├── pyproject.toml
├── uv.lock
├── README.md
├── LICENSE
├── .env.example
├── .github/
│   └── workflows/
│       ├── ci.yml
│       └── release.yml
├── installer/
│   └── install.ps1
├── scripts/
│   └── validate_dist.py
├── docs/
│   ├── architecture.md
│   └── architecture-assessment.md
├── dummy-project/
│   └── src/
├── src/
│   └── coding_agent/
│       ├── assets/
│       │   └── hashcode.svg
│       ├── cli.py
│       ├── config.py
│       ├── distribution.py
│       ├── paths.py
│       ├── setup_config.py
│       ├── version.py
│       ├── context/
│       │   ├── __init__.py
│       │   ├── compaction.py
│       │   ├── instructions.py
│       │   ├── project.py
│       │   └── retrieval.py
│       ├── events.py
│       ├── llm.py
│       ├── permissions/
│       │   ├── __init__.py
│       │   ├── approval.py
│       │   ├── engine.py
│       │   └── rules.py
│       ├── state.py
│       ├── verification.py
│       ├── runtime/
│       │   ├── agent_loop.py
│       │   ├── session.py
│       │   └── tool_executor.py
│       ├── graph/
│       │   ├── builder.py
│       │   ├── edges.py
│       │   └── nodes.py
│       └── tools/
│           ├── change_tracker.py
│           ├── edit_ops.py
│           ├── file_ops.py
│           ├── formatting.py
│           ├── git_ops.py
│           ├── path_utils.py
│           ├── project.py
│           ├── registry.py
│           ├── terminal.py
│           ├── text_io.py
│           └── web.py
└── tests/
```

---

## Requirements

### Installed Windows CLI

- Windows 10/11 on **x64** or **ARM64** (other architectures are rejected by the installer)
- Windows PowerShell 5.1 or PowerShell 7+ to run the installer
- Python 3.14 or newer is required to run HashCode, but it does **not** need to be installed first: the installer reuses a compatible Python 3.14+ installation, or installs a private `uv`-managed Python 3.14 under the current user without changing system Python, its registry entries, or its PATH
- Internet access to the official PyPI index (`https://pypi.org/simple`) and, when `uv` is not already installed, the official `uv` GitHub releases; if no compatible Python exists, `uv` downloads its official Python build
- A [Groq](https://console.groq.com/) API key (`gsk_...`) and a [Tavily](https://app.tavily.com/) API key (`tvly-...`)
- No administrator privileges are required, and machine-level PATH/system settings are never modified

`uv` is installed automatically into the current user's profile when it is missing (`%USERPROFILE%\.local\bin`, or `%UV_INSTALL_DIR%` when set). Existing `uv` installations and user configuration are left in place.

### Source checkout (development)

- Windows is the supported and tested installation platform for HashCode 1.0.0; the source package is pure Python, but macOS/Linux installation is not advertised or tested
- Python 3.14+
- [uv](https://docs.astral.sh/uv/) package manager

For C/C++ validation or formatting, optional tools include `gcc`, `g++`, and `clang-format`.

---

## Installation

### Install on Windows (recommended)

The target experience is one PowerShell command:

```powershell
irm https://YOUR-DOMAIN.com/install.ps1 | iex
```

> **Important:** `YOUR-DOMAIN.com` is an intentional placeholder. No installer domain is
> hosted by this repository yet. The command only works after a maintainer deploys
> `installer/install.ps1` over HTTPS at that path and publishes a release; see
> [Installer hosting and deployment requirements](#installer-hosting-and-deployment-requirements).
> Do not replace the placeholder with an unverified third-party mirror.

The installer:

1. Detects Windows and the processor architecture (x64 or ARM64; other architectures are rejected).
2. Uses an existing `uv` executable, or downloads the official `uv` release zip for the architecture, verifies its published `.sha256` checksum, validates the downloaded archive, runs `uv --version` against the staged binary, and only then atomically installs it under `%USERPROFILE%\.local\bin` (or `%UV_INSTALL_DIR%`). Temporary downloads are removed on success, failure, or interruption.
3. Finds a compatible Python 3.14+ interpreter (`py`/`python` or `uv python find`) and verifies it before use. If none is found, `uv` installs a private managed Python 3.14 with `--no-registry --no-bin`, so system Python and system PATH/registry are untouched.
4. Installs the published `hashcode-cli` package from the official PyPI index into an isolated `uv` tool environment (never a clone, global package install, or editable/development install; never the unrelated `hashcode` PyPI project). It supports fresh installs, reinstall/upgrade of the latest release, and pinned versions via `-Version 1.0.0` or `$env:HASHCODE_VERSION = '1.0.0'`, and verifies that the installed package metadata matches a requested pin.
5. Determines the normalized tool executable directory from `uv tool dir --bin` (honoring `UV_TOOL_BIN_DIR`, `UV_TOOL_DIR`, `UV_INSTALL_DIR`, and `XDG_DATA_HOME`) and adds it to the **current-user** PATH only when missing. Existing entries are compared normalized (case-insensitive, trailing-slash and `..` equivalent); unrelated entries and the registry value kind are preserved, an empty/missing PATH value is handled, and the current process PATH is updated for the rest of the installer session. Windows is notified of the environment change so new terminals pick it up.
6. Verifies the real installed `hashcode.exe --version` and `hashcode.exe --help` from a fresh temporary directory outside the repository with `PYTHONPATH`/`PYTHONHOME`/`VIRTUAL_ENV` cleared (preventing a development-checkout import), checks that the reported version matches the installed package metadata, and checks that `setup`, `update`, and `uninstall` are present.
7. Never modifies or deletes existing HashCode configuration.

The installer is idempotent: running it again updates/replaces the single `hashcode-cli` tool environment instead of creating duplicates and does not duplicate PATH entries. An interrupted run can safely be repeated. It never requests administrator rights, never changes machine-level PATH, and never runs arbitrary remote commands.

Optional environment overrides for the user-level locations:

```powershell
$env:UV_INSTALL_DIR = "$env:LOCALAPPDATA\uv\bin"      # uv.exe download location
$env:UV_TOOL_DIR = "$env:LOCALAPPDATA\uv\tools"        # isolated tool environments
$env:UV_TOOL_BIN_DIR = "$env:LOCALAPPDATA\uv\bin"      # hashcode.exe/coding-agent.exe shims
.\installer\install.ps1 -Version 1.0.0
```

Set the same overrides in future terminals when using `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`, or simply use the default user locations.

Once a maintainer has published a release, the same isolated installation can also be performed manually with `uv`:

```powershell
uv tool install --no-config --default-index https://pypi.org/simple hashcode-cli
```

If you install manually with `uv` and see a warning that `uv`'s tool bin directory is not on PATH, add the normalized output of `[System.IO.Path]::GetFullPath((uv tool dir --bin).Trim())` to your user PATH or rerun the installer. The PyPI distribution name is `hashcode-cli` (the `hashcode` name on PyPI belongs to an unrelated project). It provides the `hashcode` command and a backward-compatible `coding-agent` entry point.

### Installer hosting and deployment requirements

`installer/install.ps1` is ready for static hosting, but this repository does **not** operate a public domain for it. To host it:

- **Exact URL:** publish the repository's `installer/install.ps1` unmodified at `https://YOUR-DOMAIN.com/install.ps1` (HTTPS only, with a valid certificate; no plain HTTP, no self-signed certificate instructions, and no redirects to untrusted origins).
- **Serve bytes, not generated commands:** use a static file host/CDN with a `text/plain` or `application/octet-stream` content type. Do not make the URL return per-user scripts or proxy arbitrary content. Because `irm ... | iex` executes whatever that URL returns, the domain and its write access must be tightly controlled.
- **Verify provenance:** record the SHA-256 of `installer/install.ps1` in the GitHub release notes or a signed release artifact and verify the hosted file matches (for example, compare `Get-FileHash` of the deployed file with the release checksum). Keep the installer source in this repository so users can inspect it before running.
- **Official download sources only:** the installer queries only `https://github.com/astral-sh/uv/releases/download/...` for `uv` and validates the published `.sha256` checksum before extracting or running it. When no compatible Python exists it uses `uv python install`'s official Python builds without registry/PATH changes. It installs HashCode only from `https://pypi.org/simple`, ignores third-party `UV_*` index/find-links/configuration environment variables for that invocation, and rejects invalid version strings.
- **No secrets or privilege escalation:** do not add credentials, tokens, administrator checks, or `Set-ExecutionPolicy` machine-wide changes to the hosted script. Installer updates should be released and reviewed through the repository.
- **Safe behavior:** the script uses user-level directories only, preserves unrelated PATH entries/files, and is safe to rerun after an interruption.

If you cannot host the script yet, use the developer manual alternative below or the direct `uv tool install` command above after a release is published.

### Developer manual alternative (source checkout)

Use this when developing HashCode or when you prefer to manage the environment yourself. It keeps dependencies inside the checkout's `.venv` and does not modify user PATH or use administrator rights.

1. Clone the repository:

```powershell
git clone https://github.com/JawadSher/HashCode.git
cd HashCode
```

2. Install Python 3.14 and locked dependencies into the project environment:

```powershell
uv sync
```

3. Configure API keys with a project `.env` file or the guided setup:

```powershell
Copy-Item .env.example .env
# or store keys per-user:
uv run hashcode setup
```

Run the checkout with `uv run hashcode` (or `uv run python main.py`). For a manual isolated user-level tool install after a release is published, use the direct `uv tool install` command in the previous section.

Then add your credentials:

```env
GROQ_API_KEY=your_groq_api_key_here
TAVILY_API_KEY=your_tavily_api_key_here
# Optional overrides:
# GROQ_MODEL=openai/gpt-oss-120b
# CODING_AGENT_MODE=build
# CODING_AGENT_PERMISSION_MODE=ask
# CODING_AGENT_AGENT_LOOP=1
# Opt-in web research on error requests (1/0; default off)
# CODING_AGENT_ERROR_RESEARCH=0
# CODING_AGENT_DEBUG=0
# Opt-in persistent sessions (1/0; default off) and optional store path
# CODING_AGENT_PERSIST_SESSIONS=0
# CODING_AGENT_SESSION_DB=
```

Existing project `.env` files remain fully supported. You can also run `uv run hashcode setup` to store your keys in the per-user configuration file described below. Never commit `.env` or paste API keys into source files or logs.

---

## Windows CLI Commands

### First-time setup

After installation, open a new terminal (or use the current one after the installer refreshed PATH) and run:

```powershell
hashcode setup
```

`hashcode setup`:

- Shows only whether each key is configured or missing/invalid; it never prints a key value.
- Reads input hidden while typing and validates that `GROQ_API_KEY` starts with `gsk_` and `TAVILY_API_KEY` starts with `tvly-`, is long enough, and is not a placeholder or malformed value.
- Writes keys atomically to `%APPDATA%\hashcode\config.env` (or `$env:HASHCODE_CONFIG_DIR\config.env` when that test/advanced override is set), preserving comments, unrelated settings, and key order.
- Keeps a valid existing key when you press Enter on a blank answer; forces replacement of an invalid existing value.
- Leaves the configuration unchanged if you cancel with `Ctrl+C` or the write fails.
- Preserves project `.env` files and environment variables. Configuration precedence is: explicit environment variables → current project `.env` → source-checkout `.env` (when running from a checkout) → per-user `%APPDATA%\hashcode\config.env`. Environment variables always win, so `hashcode setup` never overrides an explicitly set key.

The per-user configuration file is private to your account; it is never included in the package or installer, and HashCode never logs its values.

### Start HashCode

Change to any project directory and run:

```powershell
hashcode
```

HashCode starts its OpenTUI interface in the current directory, detects the project, and distinguishes casual conversation from project work. The OpenTUI runtime is provisioned automatically on supported Windows systems. Run `hashcode --help` for all options.

### Command reference

| Command | Purpose |
|---|---|
| `hashcode` | Start the OpenTUI interactive agent in the current directory |
| `hashcode --version` / `hashcode -V` | Show the installed version |
| `hashcode --help` / `hashcode -h` | Show usage and commands |
| `hashcode --session <id>` | Resume or create a persistent session with this ID |
| `hashcode --new-session` | Start a new persistent session |
| `hashcode --list-sessions` | List persisted session IDs and exit |
| `hashcode --delete-session <id>` | Delete one persisted session and exit |
| `hashcode setup` | Guide configuration of `GROQ_API_KEY` and `TAVILY_API_KEY` |
| `hashcode update` | Update to the latest published release from official PyPI |
| `hashcode update 1.0.0` / `hashcode update --version 1.0.0` | Install (pin) a specific release version |
| `hashcode uninstall` | Remove the HashCode tool; user configuration is preserved |
| `hashcode uninstall --purge-config` | Also remove HashCode-owned configuration/history/session files |
| `hashcode uninstall --yes` / `-y` | Skip the uninstall confirmation prompt |

### Persistent sessions

By default HashCode uses an in-memory LangGraph checkpointer, so a new process
starts with a fresh random thread. To keep session-scoped state across runs, use
`--session <id>` (resume or create), `--new-session` (generate and print an ID),
or set `CODING_AGENT_PERSIST_SESSIONS=1` to persist every interactive run. Set
`CODING_AGENT_SESSION_DB` to override the default store location
(`%APPDATA%\hashcode\sessions.sqlite3` on Windows, or the platform config
directory elsewhere).

The SQLite store uses Python's standard library only. It persists LangGraph
checkpoints, pending graph writes, and the session change journal through the
existing allowlisted serializer. Each new task still starts with fresh
task-scoped fields, while session-scoped fields (mode, permission mode, retry
limit, session allowlist, change journal, and change summary) carry forward.
Interrupted graph runs resume from their last checkpoint when the session is
reopened, and `/undo` can roll back changes from an earlier process because the
journal travels with the checkpoint. The store contains project content, so it
is treated as private local state; use `--delete-session <id>` to remove a
session explicitly, or `hashcode uninstall --purge-config` to remove all
HashCode-owned session data. Session IDs may contain letters, digits, `.`,
`_`, `:`, and `-` (1-128 characters, starting with a letter or digit).

### Updating

```powershell
hashcode update
# or pin a specific published release
hashcode update 1.0.0
```

- Updates replace the existing isolated `uv` tool environment in one step; no duplicate tool installations are created.
- Installs come only from `https://pypi.org/simple` with third-party uv index/find-links configuration ignored for the command; the package is always `hashcode-cli`.
- Version strings are validated before use (a leading `v` is accepted and normalized); invalid values are rejected with exit code `2`.
- The update result is verified with `uv tool list --no-config`: the installed metadata version must exist and must match a requested pin. If verification fails, the command exits non-zero, reports the mismatch, and preserves existing configuration.
- Existing user configuration is preserved. A failed update does not modify configuration or remove user files.
- When `hashcode update` runs from inside the `uv`-managed tool environment on Windows, replacement is scheduled to run after the current HashCode process exits so the running installation is not mutated underneath itself. The deferred helper also checks the installed version after exit. Exit HashCode and wait for the update to finish, then check `hashcode --version` in a new terminal; rerun the installer if the old version is still reported.

### Uninstalling

```powershell
hashcode uninstall
```

By default only the `hashcode-cli` entry is removed from the `uv` tool environment. API configuration (`%APPDATA%\hashcode\config.env`), theme preferences (`config.json`), history, and persistent session data (`sessions.sqlite3`) are preserved. Project files and the structured `events.jsonl` log are never touched.

Uninstall does **not** remove `uv`, other `uv` tools, or your user PATH entry, and it leaves unrelated data alone. Removing an already-uninstalled HashCode tool is treated as success (repeat-safe). The command verifies with `uv tool list --no-config` that `hashcode-cli` is gone before deleting any configuration; if verification fails, configuration is preserved and a non-zero exit code is returned.

To explicitly remove HashCode-owned user configuration as well:

```powershell
hashcode uninstall --purge-config
```

You will be asked to confirm (or pass `--yes` in scripts). `--purge-config` removes only HashCode-owned files in `%APPDATA%\hashcode` (`config.env`, `config.json`, `history`, `sessions.sqlite3` with any SQLite sidecars, and `.config.env.*` temporary files) and removes the directory only if it is then empty. Unrelated files in that directory, other environment variables, and all projects/logs are left in place.

When run from inside the active `uv` tool environment, uninstall is scheduled to run after HashCode exits. The helper retries briefly if files are still in use and treats an already-absent tool as success. If it cannot complete, run `uv tool uninstall hashcode-cli` manually after closing HashCode; configuration cleanup only happens after a successful uninstall.

---

## Usage

The interactive terminal opens with a compact three-row block wordmark and a
vertically centered welcome composer. After the first request, the welcome view
clears and the transcript grows from the top while the active composer follows
the latest output near the terminal bottom. Submitted requests appear once in a
separate shaded transcript panel. Assistant replies are separated from the
progress status and the next input. The opencode-inspired composer is a
highlighted `┃` input panel showing the active agent and model, a placeholder on
the empty line, a four-row dark composer with model and permission metadata on
its bottom row, and a right-aligned shortcut footer. Shift+Tab cycles Build,
Plan, Explore, and Review modes; Ctrl+P opens the searchable command picker.
Press Escape in the picker to restore the current draft. Press Enter to send
and Ctrl+Enter to add a line. User-facing
replies and proposals stream into the terminal while they are generated. While
the model is working, a live spinner shows the current phase. Actual tool calls
appear as a collapsed count by category; use `/activity` to expand the latest
group or `/activity off` to collapse it. `/tools` and `/thinking` are aliases
for `/activity`;
private model reasoning is not displayed or written to disk. Output
uses the same visual language: `▣` completion markers, inline `┃` permission
dialogs with a highlighted input row, colored Markdown headings, bullets,
inline code and
emphasis, `✗`/`✓` stage markers, and compact task summaries; provider errors
are shown once with their actionable reason. The default theme is `opencode`
(warm dark palette). Use `/help` to see commands, `/theme` to list themes, and
`/theme monochrome` (or `tokyo-night`, `catppuccin-mocha`, `dracula`, `nord`)
to switch and save a preference. On legacy or non-UTF-8 terminals the markers
fall back to ASCII. `/mode` displays the current mode; `/mode build`,
`/mode plan`, `/mode explore`, or `/mode review` changes the session mode.
`/undo` lists this session's tracked changes, asks for confirmation, and rolls
them back using the conflict-aware change journal; files changed later by the
user are preserved and reported as conflicts. `/status`, `/clear`, and `/exit`
are also available. Commands are handled locally and are not sent to the model. Preferences use
`%APPDATA%/hashcode/config.json` on Windows and
`$XDG_CONFIG_HOME/hashcode/config.json` (or `~/.config/hashcode/config.json`)
on Linux and macOS. `NO_COLOR` disables color, and piped/non-TTY sessions use
plain input and output.

The terminal font is chosen by your terminal, not by HashCode. The interface
uses Unicode box drawing, half blocks, and a braille spinner, so a monospace
font with broad Unicode coverage (for example Cascadia Code, JetBrains Mono, or
MesloLGS NF) gives the intended look.

### Run with Python

Run through the project environment so all declared dependencies are available:

```bash
uv run python main.py
```

If you prefer calling `python` directly, activate the project environment first
(`.venv\Scripts\activate`) or use `.venv\Scripts\python main.py`. Running
`main.py` with an unrelated system Python fails with `ModuleNotFoundError` for
dependencies such as `rich`.

### Run through the installed CLI

Once HashCode is installed with the Windows installer or `uv tool install hashcode-cli`, start it from any project directory:

```powershell
hashcode
```

In a source checkout, use `uv run hashcode` (the legacy `uv run coding-agent` entry point is also available) or `uv run python main.py`.

### Exit the agent

Enter one of:

```text
/exit
exit
quit
q
```

You can also press `Ctrl+D` (or close the input stream) to exit immediately. The startup header lists these options. After a task finishes, the agent starts a new prompt automatically instead of closing, so use one of the exit commands to end the session. `Ctrl+C` while typing only cancels the current input.

In an interactive terminal, press `Enter` to submit a request. Press `Ctrl+J` to insert a newline in the request. Some terminals can map `Shift+Enter` to `Ctrl+J`; terminals that send the same key code for `Enter` and `Shift+Enter` need a terminal keybinding to distinguish them.

### Conversation vs project requests

Each non-command message is routed locally (no LLM call, no tokens) before any model request or project scan:

| Message | Route | What runs |
|---|---|---|
| `Hi, how are you?`, `hello`, `thanks`, `who are you?`, `what can you do?`, `what is 2+2` | **Conversation** | One lightweight LLM reply. No project discovery, file reads, code retrieval, Git inspection, run-level approval prompt, tool loop, verification, or file changes. |
| `analyze my project`, `fix app.py`, `review src/auth.py`, `run the tests`, a traceback, an `@file` mention, or any message with a path/coding verb | **Project** | Request analysis → project inspection → dynamic tool loop → verification/proposal/approval as needed → final report. |

Rules:

- Project cues always win. A greeting attached to real work (`hi, fix app.py`) or a request that asks to check/analyze code (`hi, check my project`) follows the project workflow.
- Questions that refer to the current context (`what does this do?`, `why does it fail?`) or ask about the user's code stay on the project route.
- When in doubt the router chooses project work, so a real task is never downgraded to small talk.
- A project tool loop that completes with a final answer and no file changes is reported directly instead of triggering extra proposal and operation-generation LLM calls. Safeguard stops never fall back to the proposal flow.
- Conversational replies emit `request_intent`, `direct_response`, and `final_report` metadata events (no prompt or reply transcript file) and return to the prompt for the next request.

The classifier lives in [intent.py](src/coding_agent/intent.py); routing is applied in `graph/nodes.py` (`user_input`, `direct_response`, `final_report`) and `graph/edges.py` (`route_after_user_input`, `route_after_agent_loop`).

---

## Example Inputs

Casual conversation (answered directly, no project scan):

```text
Hi, how are you?
thanks!
what can you do?
```

Project work (runs project analysis and the tool loop):

```text
analyze my project
D:\Projects\my-app
D:\Projects\my-app\src\auth.py
Traceback (most recent call last): ...
Fix the authentication bug in my project.
"D:\Coding-Agent\dummy-project\src\calculator.py" read this file and fix the bugs
```

The agent supports:

- Project-directory analysis
- Specific-file investigation
- Traceback and exception analysis
- Natural-language bug requests
- Source-file modifications after approval
- New-file creation after approval
- Targeted content insertion and replacement after approval
- Related bug discovery within the target file
- `@file` / `@folder` mentions to pull specific paths into context
- Project instructions from `AGENTS.md`, `CLAUDE.md`, `.cursorrules`, or `README.md`

---

## Human-in-the-Loop Workflow

At the start of a coding project request in Build mode, the agent asks for one run-level approval. Conversational messages and read-only modes skip this prompt:

```text
Approve targeted code modifications for this run? (yes/no):
```

After the run is approved, the agent generates a structured operation plan and asks for approval for every runtime-derived side-effect stage. The stage comes from the operation's registry metadata and, for deletions, the runtime deletion preview (project root, folder, or file); model-supplied `approval_stage` and `approval_reason` values are ignored and never presented as trusted justification. The prompt shows runtime registry/permission facts, the target, arguments, and any diff or deletion preview:

```text
create_file · create_file
Stage  create_file
Target  src/new_module.py
Risk  write
Reason approval needed  Tool 'create_file' (write) requires explicit approval under permission mode 'ask'.
Description  Create a new file with complete content (idempotent if content matches).

Allow this action?  yes / always / no
```

Supported approval stages include:

- `create_file`
- `edit_file`
- `replace_content`
- `insert_content`
- `delete_file`
- `delete_folder`
- `delete_project`

Each stage has to be approved before its operation is applied. Rejecting all stages produces no file modifications; rejecting one stage leaves the other approved stages unaffected. Edit stages show a unified diff preview before the prompt.

### Permission and Approval Engine

Every tool execution passes through the centralized engine in [permissions/](/D:/Coding-Agent/src/coding_agent/permissions) — whether the call came from the LLM tool-loop or from a graph operation plan. The LLM chooses the tool; the runtime decides whether it may run.

- `rules.py` — configurable rules: secret-file patterns, protected project/system paths, dangerous/install/potentially-destructive command patterns, safe validation commands, per-tool overrides, and JSON-backed saved rules. Defaults are examples, not hard-coded universal law.
- `engine.py` — `PermissionEngine` returns an `allow` / `ask` / `deny` decision with the triggering rule and a reason. `PermissionPolicy` preserves the legacy facade used by the graph and runtime (`evaluate`, `classify`, `confirm_stage`, `grant_session`, `remember_rule`).
- `approval.py` — one approval prompt showing the stage, tool name, description, operation, target file/resource, arguments or command, risk, permission decision, reason approval is needed, and a diff/deletion preview where applicable.

| Decision | Typical scope |
|---|---|
| `allow` | Project reads, directory listing, code search, Git status, and approved safe validation commands |
| `ask` | File create/modify/delete, dependency installs, destructive or potentially destructive commands, and external resources where policy requires approval |
| `deny` | Paths outside the project boundary, secret files unless separately authorized, protected system/project paths, and policy-prohibited commands |

Hard security checks run before modes, overrides, saved rules, and session approvals, so nothing can silently allow a boundary escape, protected path, secret file, or forbidden command. LLM-supplied risk or permission metadata is ignored; the registry's declaration is authoritative.

| Mode | Behavior |
|---|---|
| `ask` (default) | Prompt for every side-effecting stage |
| `auto` | Allow edits/creates; deletions, installs, and destructive commands still require approval |
| `readonly` | Deny all side effects; read-only tools are allowed after hard checks |

Set the mode with `CODING_AGENT_PERMISSION_MODE` in `.env`. Secret access is controlled separately: `CODING_AGENT_SECRET_FILE_POLICY` accepts `deny` (default), `ask`, or `allow`, so `.env` access must be authorized explicitly and never follows the general permission mode. `.env.example`-style templates are not treated as secret files. Optional saved per-tool decisions can be loaded with `CODING_AGENT_PERMISSION_RULES_PATH` (a JSON file such as `{"tool_decisions": {"replace_text": "allow"}}`).

Approvals support approve once (`yes`) or reject once (`no`); answering `always` grants a session-scoped approval for that tool without disabling hard security checks. Deletions keep their typed confirmation scaled to the blast radius. The graph re-evaluates permissions at apply time and requires a runtime-issued approval receipt for every `ask` operation, so an approved plan whose arguments change cannot execute unreviewed.

### Agent Modes

Agent modes are a separate, higher-level capability control from permission modes. Permission modes decide **how** side effects are approved; agent modes decide **what the agent may do at all**. Set the mode with `CODING_AGENT_MODE` in `.env` (default: `build`; unknown values fall back to `build`). Mode restrictions are enforced in [modes.py](/D:/HashCode/src/coding_agent/modes.py), the permission engine, the runtime tool executor, and the graph — not only in system prompts.

| Agent mode | Purpose | Tool surface and restrictions |
|---|---|---|
| `build` (default) | Implement features and modify code | 23-tool policy-derived surface: safe read, search, inspection, static-check, and precise edit tools; writes and commands follow the permission policy. Deletion tools, `git_restore`, and `tavily_search` are registered but unoffered by default (policy-gated/opt-in) |
| `plan` | Analyze a task and produce an implementation plan | Read, search, dependency/structure inspection, and static syntax checks only; no file changes, destructive actions, or command execution |
| `explore` | Understand a project or investigate code | Strictly read-only project structure, file reading, search, and static checks; no writes or execution |
| `review` | Review changes and identify bugs/security problems | Read-only tools plus `run_tests` and `run_command` limited to safe validation commands (tests, linters, type checks, and read-only Git commands such as `git diff` / `git status`); no automatic modifications |

Non-build modes filter the tool definitions offered to the model, deny disallowed tools and capabilities in `PermissionEngine` (rule `agent_mode`) and again in the runtime (structured `mode_restricted` denial), skip the modification approval prompt, route directly to the final report without planning or applying edits, and refuse edit generation/application even if called directly. Review mode still respects a `readonly` permission mode. Build mode keeps the existing approval and permission behavior unchanged.

### Tool Registry and Dynamic Agent Runtime

All 29 tools are registered in [registry.py](/D:/Coding-Agent/src/coding_agent/tools/registry.py) with a unique name, description, JSON input schema, execution handler, permission category (`read` / `write` / `execute` / `destructive`), risk classification, functional category, and approval stage. The registry powers native LLM tool-calling, argument validation, permission classification, execution, and result normalization — adding a tool is a one-line registration.

Tools are grouped into functional categories (`project`, `files`, `search`, `editing`, `validation`, `execution`, `git`, `web`, `deletion`). Native tool definitions are authoritative and carry category-prefixed descriptions so the model can choose the right category without a duplicated full text catalog in the loop prompt. `openai_tools(names=..., categories=...)` keeps the exposed surface small and extensible.

Every call made through `REGISTRY.execute()` returns one normalized envelope:

```json
{"success": true, "tool": "read_file", "result": {"content": "..."}, "error": null, "duration_ms": 3, "truncated": false}
```

Unknown tools, malformed arguments, schema violations, handler exceptions, and oversized outputs are all converted into this shape instead of crashing the agent. `dispatch()` remains available for legacy raw callers.

Native tool calling lives in `LLMClient.chat_with_tools()` ([llm.py](/D:/Coding-Agent/src/coding_agent/llm.py)). It sends Groq's OpenAI-compatible function definitions with `tool_choice="auto"` (verified against the Groq SDK and model docs for `openai/gpt-oss-120b`), accepts per-call model overrides (`model`, `temperature`, `max_tokens`), and returns a normalized response (`content`, `tool_calls`, `finish_reason`, `has_tool_calls`). Each tool call carries its `id`, `name`, parsed `arguments`, `raw_arguments`, and validation metadata. Malformed JSON, unknown or unoffered tools, and schema-invalid arguments are reported in-band rather than raised, and the client never executes tools or checks permissions — that remains the runtime's job.

The dynamic runtime lives in [runtime/](/D:/Coding-Agent/src/coding_agent/runtime):

- `agent_loop.py` — the LLM ↔ tool conversation loop, bounded by max steps and max tool calls per turn.
- `tool_executor.py` — validates each tool name/arguments, enforces the project path boundary, classifies the call with the permission engine, requests approval when needed, serves validated cached reads, executes authorized tools through the registry, and forwards the normalized result to the model.
- `session.py` — per-run conversation, counters, repeated-call detection, evidence cache, and change tracking.
- `evidence.py` — bounded, versioned, thread-safe read-through cache for an explicit allowlist of safe read-only inspection tools (the latest cached entry is validated against path + mtime/size/content fingerprint before reuse; `run_command`/`run_tests` reset it and mutations invalidate affected paths).

The model is offered a metadata-derived per-mode tool surface in Build mode: 23 safe read, search, inspection, static-check, and precise edit tools (`list_directory`, `find_files`, `get_project_structure`, `get_file_metadata`, `read_file`, `read_file_lines`, `search_in_file`, `search_project`, `find_function_or_class`, `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax`, `get_file_diff`, `git_status`, `git_diff`, `git_log`, `run_command`, `run_tests`, `replace_text`, `replace_lines`, `insert_lines`, `create_file`). Plan, Explore, and Review modes replace this surface with the read-only or safe-validation tools allowed by that mode. Destruction/deletion tools, `git_restore`, and `tavily_search` are registered but unoffered by default (policy-gated/opt-in). The runtime re-checks every call against the active agent mode. Writes and commands follow the permission policy; rejected calls are returned to the model as structured denials so it can adapt. If the loop applies changes, the graph routes to validation. If it completes with a final answer and no file changes in any mode, the graph shows that answer directly instead of spending extra LLM calls on the proposal/approval stages. Safeguard stops (step limit, doom loop, cancellation, failure, or malformed output) never fall back to the proposal/edit-generation flow: applied changes are validated, and no-change stops report partial status directly. The classic proposal path runs only when the loop is skipped/pending or a non-Build loop completes without a substantive final answer. Safeguards include step/call limits, repeated-call and doom-loop detection, read-only timeouts, output-size limits, and segmented ordered execution that runs contiguous safe read-only calls in parallel (bounded to four workers) while writes, commands, approvals, denials, and invalid calls act as sequential barriers. Disable the loop with `CODING_AGENT_AGENT_LOOP=0`.

The runtime's read-through evidence cache (`runtime/evidence.py`) reuses successful results from an explicit allowlist of deterministic read-only tools keyed by canonical tool arguments plus an on-disk fingerprint (resolved path, mtime/size, content or bounded directory-tree digest). Permission evaluation and approval happen before any cache lookup, so denied calls, secret paths, and rejected `ask` prompts never receive cached data; secret paths are also never stored. Cached envelopes retain the normal structured shape with non-sensitive `cache_hit` / `cache_source` metadata and an `evidence_ref` / `evidence_version` that can be resolved while the target fingerprint still matches. Mutating tools invalidate affected paths (and directory/search entries that contain them), while `run_command`/`run_tests` increment the workspace generation and clear the cache; oversized or failed results are not cached, and entry count/size are bounded with LRU eviction. Cache emissions (`evidence_cache` hit/miss/invalidate) are content-free. Classic proposal and edit-generation prompts refresh the target from disk and label stale fallbacks explicitly instead of presenting pre-edit snippets as current.

### File Safety, Encoding, and Rollback

All file, search, project, formatting, and Git paths are resolved through `tools/path_utils.resolve_project_path` against the approved project root. Traversal (`..`), outside absolute paths, and symlink/junction escapes are rejected; search and structure traversal skip reparse-point escapes, and deleting a symlink removes the link without touching its target.

Before an existing file is modified or deleted, a safety copy is written next to it as `<name>.coding-agent.bak` (numbered `.coding-agent.N.bak` when an earlier backup exists, so backups are never overwritten). Edits return a unified diff and show it in approval prompts. `tools/text_io.py` preserves UTF-8 with or without BOM, UTF-16/UTF-32 BOM files, and legacy cp1252/latin-1 fallbacks, along with the original newline style. Proposed content is syntax-validated before writing; after writing (and any formatter pass), syntax is validated again and the exact previous bytes are restored if validation fails. Validation failures are reported in tool results and in the final report.

A session-scoped `ChangeJournal` (`tools/change_tracker.py`) records exact before/after bytes and metadata for every create, modify, and delete. Rollback runs in reverse order, is exposed through `rollback_changes(state)` and `AgentSession.rollback_changes()`, and refuses to overwrite files changed by the user after the agent wrote them, reporting conflicts instead. If an approved apply batch fails partway through, changes from that batch are rolled back automatically. The final report lists tracked changes, validation errors, and this rollback strategy.

Git integration lives in `tools/git_ops.py`. `git_status`, `git_diff`, and `git_log` are read-only inspection tools (Git is invoked with argument lists, never a shell) and are part of the starter set. Before any mutating tool runs in a dirty repository, the runtime requires a successful Git inspection (`git_status`/`git_diff`) and returns a `git_inspection_required` denial until the existing user changes have been inspected; clean repositories are recognized automatically. `git_restore` requires approval, targets one explicit project file, refuses to restore an entire project, and refuses to discard changes not made by the current agent session unless the caller explicitly passes `allow_unrelated=True`. The agent is instructed never to commit, push, or discard unrelated user changes automatically, and no Git tool commits or pushes.

### Verification and Recovery

Successful tool execution is not treated as proof that a task is complete. The `validate_changes` node runs the Phase 8 verification lifecycle in [verification.py](/D:/HashCode/src/coding_agent/verification.py):

1. **Inspect** every modified file (existence, readability, encoding, size; approved deletions are expected to be gone).
2. **Generate a diff** from the exact before/after bytes recorded in the session change journal.
3. **Run syntax checks** for the modified files.
4. **Run relevant tests** when a test suite exists, or execute modified Python entry files directly when it does not.
5. **Run linting/formatting** where the project explicitly configures it (`[tool.ruff]`, `[tool.black]`, `[tool.pylint]`, `.flake8`, `ruff.toml`, `.pylintrc`, ...).
6. **Inspect errors** and aggregate every failure into `validation_errors`.

Results are stored as structured evidence on the graph state: `verification_steps`, `verification_diff`, `tests_executed`, `tests_status`, `lint_status`, and `lint_results`. A test status is `passed` only when a runner actually executed and returned success; when no tests exist the status is `not_run` and the agent says so instead of claiming test success. The same rule applies to lint: a configured but unavailable tool is recorded as skipped, never passed.

Verification builds a profile-aware plan from recognized project commands, prefers targeted checks where safe, caps discovery/output diagnostics, and treats unrecognized or unsafe configured commands as not executed. On failure in Build mode with retries remaining, the graph routes back into the bounded dynamic agent loop with the validation errors, bounded verification diagnostics, diff, retry context, and fresh file evidence; any additional modifications remain permission- and approval-gated. Non-Build modes and exhausted retries retain the classic proposal/final-report routing. `retry_count` is incremented once per failed verification and bounded by `max_retries`, after which the agent stops and reports instead of looping forever.

The final report lists what changed, files created/modified/deleted, verification results, tests executed and their status, lint status, important implementation decisions, remaining issues, and rejected/skipped operations.

### Context Engineering

Context is assembled by [context/](/D:/Coding-Agent/src/coding_agent/context) within a token budget — the full project is never dumped into the prompt:

- **Project discovery** (`project.py`): identifies the project root, detects languages, frameworks, package managers, important source/test directories, likely test/build commands, relevant config files, the directory structure, and read-only Git status when available.
- **Project instructions** (`instructions.py`): loads the most specific instruction file (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, `.github/copilot-instructions.md`, `.cursor/rules`, or `README.md`). Instructions are treated as untrusted project content and never override runtime security policies or permissions.
- **Relevant code retrieval** (`retrieval.py`): extracts symbols and paths from the request, searches source files, returns small code sections with imports and definitions, and follows a few local dependencies instead of reading every file.
- **Mentions and bounded assembly** (`__init__.py`): resolves `@path` mentions against the resolved project directory (not launch cwd) inside the project boundary (secret files are skipped), adds the rolling task summary, target file content, config files, retrieved code, and optional bounded research results labeled as untrusted external content with source URLs, then truncates to the token budget.
- **Context management** (`compaction.py`): tracks estimated context tokens, bounds large tool outputs as structured JSON envelopes (never sliced JSON), and summarizes older agent-loop interactions when the conversation approaches the budget. Compaction preserves the system prompt, the original user request, recent tool turns, user constraints, security/permission decisions, inspected/changed/deleted files, pending operations, approval decisions, denials, unresolved errors, test/lint/validation results, evidence references, and execution status while stripping provider reasoning fields. A hard post-assembly check (`enforce_context_budget`) bounds initial instructions/evidence, oversized tool results, and retained turns before every LLM request, always with visible truncation markers. Compaction events (`context_compacted`) and `llm_request` metadata report sizes and flags without content bodies.
- **Bounded manual prompts** (`compaction.py`): `assemble_bounded_prompt()` combines fixed instructions with weighted sections, truncates oversized sections individually with an explicit marker, and clamps the complete prompt to the token budget. Classic proposal, operation-generation, and error-investigation prompts use it; exact target content is weighted highest for operation generation, and correction/verification evidence is preserved for retry proposals.

`inspect_project` stores the discovered profile and retrieved code on `AgentState`; the dynamic loop and proposal flow include this summary in their prompts. Final reports and events log the estimated context size and compaction count.

### Events Log

Every meaningful step is appended as JSON to `events.jsonl` (append-only and git-ignored) for inspection and replay. Starting a task adds a `run_started` marker instead of truncating earlier events, so interleaved tasks and concurrent processes retain one another's logs. Events carry a timestamp, a `type`, a `run_id`, and the active `session_id` (the CLI `thread_id` or the runtime session ID) so runs and tasks can be distinguished. Each line is written atomically under a lock; if logging fails (for example a read-only directory), the agent continues and reports one non-fatal warning to stderr.

The lifecycle is covered end to end:

| Lifecycle stage | Event type(s) |
|---|---|
| User request received | `user_request` |
| Request routed by intent | `request_intent` |
| Direct conversational reply | `direct_response`, `direct_response_error` |
| Project context loaded | `project_context_loaded` |
| LLM request / response | `llm_request`, `llm_retry`, `llm_retry_exhausted`, `llm_response`, `llm_error` |
| Tool selected | `tool_selected` (plus the legacy `tool_call`) |
| Arguments validated | `arguments_validated`, `tool_call_invalid` |
| Permission decision | `permission_decision` |
| Approval result | `approval_result`, `approval_granted`, `approval_denied` |
| Tool execution | `tool_execution`, `evidence_cache` (hit/miss/invalidate) |
| Tool result | `tool_result` |
| Validation result | `verification_result`, `rollback` |
| Retry or recovery | `retry`, `retry_exhausted`, `agent_loop_stopped` |
| Final completion | `final_report`, `final_completion` |

Events record observable facts and metadata (tool name, decision, rule, reason, duration, status, counts) rather than a model's claimed explanation of its choices. Prompts, replies, and file contents are never written to the log, and values that look like secrets are redacted.

**Debug mode:** set `CODING_AGENT_DEBUG=1` to add `debug.*` events (offered tool surface, per-step model output shape, selected tool with argument keys, argument previews that summarize content as `<N chars>` instead of the body, and permission inputs/outcome). This makes tool selection traceable without treating model narration as trustworthy reasoning.

### Deletion with Approval

When you ask the agent to delete a file, a folder, or the whole project, it proposes a deletion operation and asks for approval before anything is removed. The confirmation strength scales with the blast radius:

| Target | Confirmation required |
|---|---|
| Single file (`DELETE_FILE`) | `yes` |
| Folder and its contents (`DELETE_PATH`) | Type `DELETE` |
| Entire project folder (`DELETE_PATH` on `.`) | Type `DELETE <project-folder-name>` |

Before asking, the agent shows a deletion preview: file/folder counts, total size, and the paths that will be removed. A backup is always kept next to the target as `<name>.coding-agent.bak` before removal (numbered if an earlier backup already exists), so a deletion can be undone by renaming the backup back. Deletions are restricted to the approved project directory — paths outside it are refused — and symlinks are removed as links without following their targets. Successful deletions are also recorded in the session change journal so `rollback_changes()` can restore exact original bytes without overwriting later user work.

Example requests:

```text
Delete the obsolete file src/old_module.py
Delete the whole src/old_module folder
Delete this entire project folder
```

The plan is idempotent:

- An exact existing `CREATE_FILE` result is detected and is not presented for approval again.
- A deletion whose target is already gone is detected and is not presented for approval again.
- An existing file with different content is converted into a normal edit operation instead of a duplicate create operation.
- Once a task has validated successfully, the agent continues to the next prompt rather than reprocessing the same operation plan.

The developer remains in control of the target scope and can use `exit`, `quit`, or `q` to stop the session.

---

## Streaming and Event Log

LLM responses can stream to the terminal while they are generated; no prompt or
response transcript file such as `response.md` is created. The terminal shows
short progress updates and essential approval, validation, and final-report
information.

The agent maintains a short rolling `task_summary` across LangGraph nodes. It is
passed into later prompts so each step knows which files, errors, operations,
approvals, and validations have already completed.

Persistent run diagnostics live in the structured [`events.jsonl`](events.jsonl)
log (append-only across tasks and sessions, locally generated, and git-ignored
in this repository), which records observable metadata such as request intent,
LLM request/response sizes, tool calls, permission decisions, approvals,
validation outcomes, and final reports. `run_id`/`session_id` fields and
`run_started` markers keep concurrent or interleaved runs attributable without
truncating prior events. A non-writable log location is non-fatal: the first
failure produces one stderr warning and logging is skipped thereafter. Full
prompts, full model replies, file contents, and private model reasoning are
never written to it.

---

## Dummy Test Project

The included `dummy-project/` directory contains intentional buggy files for end-to-end testing:

```text
dummy-project/
├── requirements.txt
└── src/
    ├── calculator.py
    ├── data_processor.py
    ├── config_reader.py
    └── utils.py
```

Example test run:

```bash
python main.py
```

Then enter:

```text
"D:\Coding-Agent\dummy-project\src\calculator.py" read this file and fix the bugs
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `hashcode` is not recognized after installation | Open a **new** terminal so the updated user PATH is loaded (the installer updates the current user PATH in `HKCU\Environment` and broadcasts the environment change). It prints the exact normalized tool directory; check that directory is on the new terminal's `$env:Path`, or call the printed `hashcode.exe` path directly. If you set `UV_TOOL_BIN_DIR`/`UV_TOOL_DIR`/`XDG_DATA_HOME` during installation, set the same variable in the new terminal or use the default locations. Do not copy raw `uv tool dir --bin` output if it contains `..`; use `[System.IO.Path]::GetFullPath((uv tool dir --bin).Trim())` or rerun the installer. |
| Installer or manual `uv tool install` warns that the tool bin directory is not on PATH | The normal installer adds the normalized `uv tool dir --bin` directory to your user PATH automatically. If you installed manually, add that normalized directory to the user PATH (or rerun the installer), then open a new terminal. |
| Installer cannot find or install a private Python 3.14 | The installer automatically uses a compatible existing Python 3.14+ or installs a private `uv`-managed Python 3.14. If that download fails, check HTTPS/proxy access to GitHub/PyPI and rerun, or install 64-bit/ARM64 Python 3.14+ from [python.org/downloads/windows](https://www.python.org/downloads/windows/) and rerun the installer. The installer never changes system Python, its registry entries, or its PATH. |
| Installer reports `Downloaded uv version ... does not match` or `SHA-256 checksum mismatch` | The official download was rejected before replacing any working `uv`/HashCode installation. Check network/proxy/certificate settings, remove stale temp directories only if desired, and rerun the installer; do not use unofficial mirrors. |
| Installer reports an unsupported Windows architecture | Only x64 and ARM64 are supported. Check `$env:PROCESSOR_ARCHITECTURE` (and `PROCESSOR_ARCHITEW6432` in a 32-bit shell); x86 and other architectures are intentionally rejected. |
| Installer or `uv` is blocked by execution policy | Run the installer in the current process with `irm ... | iex`, or explicitly allow just that process: `powershell -ExecutionPolicy Bypass -File .\installer\install.ps1`. Do not disable execution policy machine-wide. |
| `uv was not found` from `hashcode update` or `hashcode uninstall` | Rerun the installer (it installs official `uv` and verifies its checksum), or install `uv` from [docs.astral.sh/uv](https://docs.astral.sh/uv/). Ensure `uv.exe` is on PATH, in `%UV_INSTALL_DIR%`, or in `%USERPROFILE%\.local\bin`. |
| `hashcode update` says the update is scheduled | The update runs in a detached helper after the current HashCode process exits so the running tool environment is not replaced in place. The helper verifies the installed version after updating. Exit HashCode, wait briefly, then run `hashcode --version` in a new terminal. If it is still on the old version, close other HashCode windows and rerun the installer. |
| `hashcode update` reports that the version cannot be verified or does not match | The update failed verification or the requested pin could not be installed. Your existing configuration was not changed. Check the reported version, network access to `pypi.org`, and retry with a valid published version, or rerun the installer. |
| `hashcode` still exists after `hashcode uninstall` | Uninstall is deferred until the active HashCode process exits and retries if files are briefly locked. Exit all HashCode processes, wait a few seconds, then check `uv tool list`. If needed, run `uv tool uninstall hashcode-cli` manually; configuration is only purged after a successful uninstall. Repeating uninstall is safe. |
| `Invalid GROQ_API_KEY` / `Invalid TAVILY_API_KEY` during setup | Keys must start with `gsk_` and `tvly-` respectively, contain no spaces, be at least 16 characters, and not be placeholders. Use real keys from the provider consoles; the value is never echoed. |
| Missing or rejected API credentials when starting | Run `hashcode setup`, or check for an overriding project `.env` or environment variable. Precedence is explicit environment → project `.env` → user config. |
| Configuration needs to be reset | Run `hashcode setup` again (updates only the selected keys atomically), or `hashcode uninstall --purge-config` after closing HashCode to remove HashCode-owned config/history/session files. |
| Installer/update cannot reach PyPI or GitHub | Verify HTTPS access to `pypi.org` and `github.com` and proxy/firewall settings. HashCode ignores third-party `UV_INDEX*`/`UV_FIND_LINKS`/`UV_CONFIG_FILE` settings for its installs and always targets official PyPI; `HTTPS_PROXY`/`HTTP_PROXY` proxy variables are still honored by the tools. |
| Repeated installation | Safe. The installer replaces the single `uv` tool environment, normalizes and deduplicates the PATH comparison (case/trailing slash/`..`), and preserves configuration, unrelated PATH entries, and unrelated files. |
| Installer fails while downloading `uv` | The SHA-256 checksum is verified against the published `.sha256` file, the archive is validated, and the staged binary must pass `uv --version` before replacing any existing `uv`. Invalid/unavailable downloads are rejected before installation; temporary files are cleaned up on handled failures, and an interrupted download directory under `%TEMP%\hashcode-uv-*` can be deleted safely before rerunning. |

Installer and update/uninstall tests use local fakes and mocks; they never require paid API calls and do not touch the real user PATH or configuration.

---

## Safety and Security

The agent is designed with the following constraints:

- The Windows installer requires no administrator privileges, hardcodes no credentials, installs only into user-level directories, is safe to rerun after an interruption, and verifies the official `uv` download checksum before using it.
- Distribution installs and updates come only from the official PyPI index in an isolated `uv` tool environment; third-party uv index/find-links/configuration environment variables are scrubbed for those commands. Published releases are built, validated, and published through the protected GitHub release workflow with PyPI trusted publishing (no long-lived PyPI tokens).
- API keys are accepted from explicit environment variables, a project `.env` file, or the private per-user `%APPDATA%\hashcode\config.env` fallback; `hashcode setup` never prints keys, validates their format, and writes configuration atomically. Keys are never written into generated files or logs.
- Uninstall removes only the HashCode tool, preserves configuration unless `--purge-config` is explicitly requested, and even then removes only HashCode-owned files and leaves unrelated files and project logs intact.
- Filesystem operations are restricted to the approved project scope; paths are resolved against that root and traversal or symlink/junction escapes are rejected for reads, searches, writes, and deletes.
- Every LLM tool call is schema-validated and classified by the permission engine before execution; denied or rejected calls are returned as structured results, never executed.
- Source and web content are treated as untrusted.
- API keys are never written into generated files or committed logs.
- File edits require explicit run-level approval.
- Existing code is backed up before targeted writes or deletes; backups use numbered names rather than overwriting earlier copies.
- Deletions require a preview plus confirmation scaled to the target (typed `DELETE` for folders, `DELETE <project-name>` for the whole project), and a `<name>.coding-agent.bak` backup is kept before removal; symlinks are removed as links without touching their targets.
- Proposed content is syntax-validated before it is written and validated again after writing; failures restore the previous bytes and are reported.
- Edits preserve existing file encoding, BOM, and line-ending conventions.
- Exact session changes are tracked for reverse rollback, which reports conflicts instead of overwriting later user edits.
- In a dirty Git repository, mutating tools require prior Git inspection; unrelated user changes are never automatically discarded, committed, or pushed.
- No full-file regeneration is used for small fixes.
- Dependency installation and destructive commands require separate approval; `git commit`, `push`, `merge`, `rebase`, and `tag` commands are treated as potentially destructive.
- Lockfiles and dependency versions are not modified unless explicitly necessary.

---

## Testing

Run the unit tests:

```bash
uv run python -m unittest discover -s tests -v
```

Compile the project source:

```bash
uv run python -m compileall -q src main.py tests
```

Run one test module:

```bash
uv run python -m unittest discover -s tests -p "test_runtime.py" -v
```

Format Python source:

```bash
uv run black src main.py tests
```

Validate built wheel/source distributions after `uv build --out-dir dist`:

```bash
uv run python scripts/validate_dist.py dist
```

Tests use mocked LLM responses, temporary directories, PowerShell library mode with local fakes, and in-memory registry overrides; none make paid API calls or modify your real installed tool, PATH, or user configuration. Distribution tests build the package and run isolated `uv tool` install, version/help/startup, config preservation, update-validation, and uninstall/purge checks in temporary tool, bin, and config directories. Installer tests cover parsing and loading under every available PowerShell executable (Windows PowerShell 5.1 and PowerShell 7+), architecture detection, Python discovery/version checks and private uv-managed Python fallback, normalized PATH merging/idempotency/registry-kind preservation/custom env overrides, SHA-256 and archive validation, staged `uv --version` verification, environment scrubbing, official install command construction and installed-version pin verification, real fake-executable post-install verification outside the repo, mocked download/install flows, and top-level file and `irm | iex` error behavior. GitHub Actions runs these checks on `windows-latest` (`.github/workflows/ci.yml`). See [docs/architecture.md §12](docs/architecture.md#12-how-to-run-tests) for the full testing notes.

### Clean Windows test checklist (disposable VM/profile)

Use a disposable Windows 10/11 VM or fresh local user profile; never run destructive install/uninstall checks against a developer install or real API-key config.

1. Confirm there is no Python, `uv`, `%USERPROFILE%\.local\bin` HashCode entry, or HashCode config initially, and use a non-admin account.
2. In Windows PowerShell 5.1 and again in PowerShell 7 (if installed), run the hosted one-command installer (after a release is published and `installer/install.ps1` is hosted). Expect exit code `0`, a private/validated Python 3.14 selected or installed, the printed normalized tool bin directory added to the **user** PATH, no machine PATH changes, and successful `hashcode --version`/`--help` verification.
3. Open a **new** terminal and run `hashcode --version` (expect `hashcode 1.0.0`), `hashcode --help` (lists `setup`, `update`, `uninstall`), and `hashcode setup` with disposable/test keys; verify `%APPDATA%\hashcode\config.env` is created with restricted user access and no secret is echoed.
4. Rerun the installer twice. Expect one `uv tool list` entry for `hashcode-cli`, no duplicate PATH entries, unchanged config, and a working `hashcode` command.
5. Test `hashcode update` and a pinned `hashcode update 1.0.0` (or another published version); confirm the version changes/verifies and config persists. Test an invalid pinned version and confirm it fails cleanly without changing config.
6. Test `hashcode uninstall --yes`; confirm the tool is removed, `uv` and unrelated tools/PATH entries remain, and config is preserved. Repeat an uninstall (including `uv tool uninstall hashcode-cli`) and confirm it is safe. Reinstall, then test `hashcode uninstall --purge-config --yes` with an unrelated sentinel file in `%APPDATA%\hashcode`; confirm only HashCode-owned files disappear and the sentinel remains.

### Manual installed-CLI smoke check

After installing on Windows, run:

```powershell
hashcode --version
hashcode --help
hashcode setup
cd D:\path\to\a\project
hashcode
```

In the interactive session, verify project detection, terminal input/submission, theme commands, approval prompts, and that exiting works. The structured `events.jsonl` log is written in the current project directory for installed packages, and no `response.md` transcript is created. Run `hashcode` from a different project directory to confirm it launches from any working directory, and reinstall/update to confirm existing user configuration is preserved.

---

## Release and Publishing (Maintainers)

HashCode is prepared for distribution as the `hashcode-cli` package on PyPI. This repository's workflows do not publish until a maintainer completes the GitHub/PyPI setup below and publishes a GitHub Release.

### One-time setup

1. Create/claim the `hashcode-cli` project on PyPI and configure a **trusted publisher** for GitHub Actions:
   - owner: `JawadSher`
   - repository: `HashCode`
   - workflow filename: `release.yml`
   - environment: `pypi`
2. In the GitHub repository, create an environment named `pypi` (Settings → Environments) and protect it with required reviewers and deployment branches/tags limited to maintainers. No long-lived PyPI API token needs to be stored.
3. Host `installer/install.ps1` at `https://YOUR-DOMAIN.com/install.ps1` according to [Installer hosting and deployment requirements](#installer-hosting-and-deployment-requirements). Update the documentation/links once a real domain exists; the repository intentionally keeps `YOUR-DOMAIN.com` as a placeholder.

### Cutting a release

1. Update `version` in `pyproject.toml` using standard PEP 440 syntax (`1.0.0`, not `v1.0.0`), refresh `uv.lock` if needed, merge the change to `main`, and confirm tests pass locally. The distribution version must be `1.0.0`; the GitHub release tag is `v1.0.0`.
2. Create and push a version tag such as `v1.0.0`, and create a GitHub Release for that tag. **Publishing the GitHub Release** (`release: types: [published]`) is the only trigger for `.github/workflows/release.yml`; ordinary pushes, pull requests, and arbitrary branches never publish.
3. The release workflow normalizes the tag's leading `v`, validates that the version matches `pyproject.toml`, installs locked dependencies on Windows, compiles and runs the full test suite, builds the wheel and source distribution, validates their metadata/entry points/assets/version with `scripts/validate_dist.py`, and generates `SHA256SUMS.txt`.
4. The `publish-pypi` job uses GitHub OIDC trusted publishing inside the protected `pypi` environment to upload the validated artifacts. The release job then attaches the wheel, sdist, and `SHA256SUMS.txt` to the GitHub Release.
5. Verify the published release page has the artifacts and checksums, verify `https://YOUR-DOMAIN.com/install.ps1` matches the release's installer source/hash, and run a fresh install/update/uninstall smoke test.

Do not store PyPI tokens in repository secrets, do not add `push`/`pull_request`/`workflow_dispatch` triggers to the publish workflow, and do not upload unreviewed artifacts built from untrusted code. All distribution artifacts must come from the workflow's validated build job.

---

## Available Tools

### Dynamic Loop Starter Set

Build-mode dynamic loop surface (metadata-derived, 23 tools): `list_directory`, `find_files`, `get_project_structure`, `get_file_metadata`, `read_file`, `read_file_lines`, `search_in_file`, `search_project`, `find_function_or_class`, `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax`, `get_file_diff`, `git_status`, `git_diff`, `git_log`, `run_command`, `run_tests`, `replace_text`, `replace_lines`, `insert_lines`, `create_file`. Destructive/deletion tools, `git_restore`, and `tavily_search` are registered but unoffered by default; Plan, Explore, and Review modes expose their own read-only/safe surfaces.

Tools are categorized so the model can choose a category before a specific tool. Not every registered tool is offered to the model in every mode: Build offers the safe read/edit/validation/git tools above; destructive/deletion tools, `git_restore`, and `tavily_search` are registered but unoffered by default.

| Category | Tools |
|---|---|
| `project` | `list_directory`, `find_files`, `get_project_structure`, `get_file_metadata` |
| `files` | `read_file`, `read_file_lines` |
| `search` | `search_in_file`, `search_project`, `find_function_or_class` |
| `editing` | `get_file_diff`, `replace_text`, `replace_lines`, `insert_lines`, `create_file` |
| `validation` | `detect_language`, `validate_syntax`, `check_python_syntax`, `check_source_syntax` |
| `execution` | `run_command`, `run_tests` |
| `git` | `git_status`, `git_diff`, `git_log`, `git_restore` |
| `web` | `tavily_search` |
| `deletion` | `preview_delete`, `delete_file`, `delete_directory`, `delete_path` |

### Git Integration

- `git_status` — read-only branch and working-tree summary (staged, unstaged, untracked, clean).
- `git_diff` — read-only unified diff for the project or one file, with optional staged/context arguments.
- `git_log` — read-only recent commit history, optionally filtered to one file.
- `git_restore` — destructive, approval-gated restore of one explicit project file from the Git index. It refuses whole-project restores and refuses to discard changes not provably made by the current agent session unless `allow_unrelated=True` is explicitly supplied with user approval.

Git tools validate paths through the approved project root, reject `.git` internals, invoke Git with explicit argument lists (no shell), and never commit or push.

### Project Exploration

- `list_directory`
- `find_files`
- `get_project_structure`
- `get_file_metadata`

### File Investigation

- `read_file`
- `read_file_lines`
- `search_in_file`
- `search_project`
- `find_function_or_class`

### Targeted Modification

- `replace_text`
- `replace_lines`
- `insert_lines`
- `create_file`
- `delete_file`
- `delete_directory`
- `delete_path`
- `preview_delete`
- `get_file_diff`

### Validation

- `run_command`
- `run_tests`
- `check_python_syntax`
- `check_source_syntax`

### Research and Formatting

- `tavily_search` (registered but not offered to the model by default; error research uses it only when `CODING_AGENT_ERROR_RESEARCH=1`)
- `detect_language`
- `format_document`
- `validate_syntax`

---

## Extending the Agent

### Add a tool

1. Implement a handler under `tools/` (return a dict; resolve path arguments with `resolve_project_path`).
2. Register a `ToolSpec` in `_build_registry()` in `tools/registry.py` with a unique name, description, JSON schema, category, permission, risk, handler, and `read_only`.
3. Expose it to the model by registering it with the right category/permission so it is derived into `STARTER_TOOL_NAMES` (Build surface, resolved lazily from `modes.BUILD_TOOL_NAMES`) and/or the mode tool lists in `modes.py`. Destructive/deletion tools, `git_restore`, and `tavily_search` stay unoffered by default.
4. Add registry, runtime, and safety tests.

Full walkthrough with code: [docs/architecture.md §10](docs/architecture.md#10-how-to-add-a-new-tool).

### Add a permission rule

- Per-tool override: `PermissionPolicy(tool_overrides={"replace_text": "ask"})`.
- Saved JSON rules: `{"tool_decisions": {"replace_text": "allow"}}` loaded via `CODING_AGENT_PERMISSION_RULES_PATH`.
- New command/path class: extend the `PermissionRules` patterns in `permissions/rules.py`.

Hard security denials (project boundary, secret files, protected paths, dangerous commands) cannot be overridden by any rule. Full details: [docs/architecture.md §11](docs/architecture.md#11-how-to-add-a-new-permission-rule).

---

## Retry Behavior

The fix-and-validation loop is limited by `MAX_RETRIES` (default 5), which initializes each task's `max_retries`:

- Successful validation ends the workflow.
- Failed validation increments the retry counter.
- Identical operations are avoided where possible.
- Repeated web searches are not performed for information already retrieved.
- Reaching the limit produces a final report instead of continuing indefinitely.

Transient Groq provider failures are retried with exponential backoff by the LLM client. Each scheduled retry emits a metadata-only `llm_retry` event (attempt, delay, error type), and exhaustion emits `llm_retry_exhausted`; prompts, responses, and provider error messages are never logged. Non-transient provider errors raise immediately without retrying.

---

## Roadmap

- Interactive project and file selection
- Structured edit approval diff preview
- Additional language formatters
- Native pytest result parsing
- MCP tool integration
- Parallel project analysis
- Git-aware change review

---

## Contributing

Contributions are welcome.

1. Fork the repository.
2. Create a feature branch.
3. Make your changes.
4. Add or update tests.
5. Run formatting and validation.
6. Open a pull request.

Please do not commit API keys, `.env` files, runtime logs, backups, or personal project data.

---

## License

This project is licensed under the [MIT License](LICENSE).

Copyright © 2026 JawadSher

---

<div align="center">

Built with Python, LangGraph, Groq, and Tavily.

</div>
