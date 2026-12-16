# BugHunter — Phase 1 Architecture and Implementation Blueprint

*Prepared 12 October 2026 from a source-level audit of the three upstream repositories (public default branches, cloned fresh). Latest upstream commits seen: Autonomous-Web-Testing-Agent 2026-09-11, qa-agent 2026-04-25, autonomous-qa-agent 2026-03-26. Your local copies may differ, so re-check anything marked \[R\] against your own folder.*

**Evidence labels.** **\[V\]** = verified by running code in my sandbox (Linux, Python 3.12.3, Bun 1.4.3; not Windows). **\[R\]** = verified by reading source, not executed. **\[C\]** = a README claim I did not confirm. I did not run anything against a live LLM or a live website, so this document contains no performance or accuracy numbers.

## 1. Executive summary and Phase 1 scope

**Decision.** Build BugHunter as one Python 3.12 application. Use `autonomous-qa-agent` (repo 3) as the backbone, because it is the only repo with a tested Python crawler, data models and reporters. Port the detector logic and the Observe–Think–Act loop from `qa-agent` (repo 2), which is TypeScript on Bun and cannot be merged into a Python process. Take only the retry and failure-analysis ideas from `Autonomous-Web-Testing-Agent` (repo 1), which is a scripted test runner, not an explorer. Then write the five things none of the repos has: a scope and authorization controller, a network guard plus action validator, a reproduction and verification engine, a model-provider abstraction, and an evidence-redaction layer.

**Phase 1 does:**

- Accept one authorized URL plus a scope file, and refuse to run without both.
- Crawl same-origin pages with depth, page, time and request-rate limits.
- Explore interactive flows with an LLM agent restricted to read-only or safely reversible actions.
- Detect console errors, failed HTTP requests, broken images, form-validation problems and accessibility violations with deterministic code.
- Replay each suspected bug in a fresh browser context to label it confirmed, flaky or not reproduced.
- Deduplicate, score, and write `findings.json`, a self-contained `report.html`, and an evidence folder.

**Phase 1 does not:** modify any source code, perform security scanning or exploitation, run credential attacks, generate high request volume, submit payments or messages, delete or modify records, or run LLM-generated code or shell commands. Authenticated crawling is limited to an optional pre-made Playwright `storage_state` file that is never shown to the LLM. Phase 2 (repair) consumes only the `findings.json` contract defined in section 7.

## 2. Repository audit and component reuse matrix

### 2.1 Autonomous-Web-Testing-Agent (repo 1) — Python, about 1.3k lines

- **What it is \[R\]:** Gemini converts a natural-language requirement into a JSON step plan (9 actions); Playwright runs the plan with retries, saves a failure screenshot, and Gemini suggests a recovery. There is no crawler, no detector and no exploration.
- **Verified \[V\]:** the pinned dependencies (`google-genai==2.22.0`, `playwright==1.62.0`, `mcp==2.2.0`) install, and `from mcp.server import MCPServer` imports. No LLM call was run.
- **Problems \[R\]:** the model ID is hard-coded in two places and I cannot confirm that ID exists; `navigate` has no scope check; `submit` calls `form.submit()`, which is state-changing and bypasses validation; the browser is launched headed; every failure screenshot goes to one fixed path and overwrites the last; the MCP server returns static text and does not run tests; there is no test suite, only a `local_test.py` script; generated reports and screenshots are committed to the repo.
- **Verdict:** reuse ideas (retry policy, failure-analysis prompt shape), not code.

### 2.2 qa-agent (repo 2, package name `agentforge`) — TypeScript on Bun, about 7.6k lines including tests

- **More than its README says \[R, not read in depth\]:** an auth subsystem (login detection and execution, TOTP/MFA, encrypted credential store), a single-page agent, layout audit, visual regression (pixelmatch), a test generator and executor, and an MCP server.
- **Core loop \[R\]** (`src/agents/exploratory.ts`, 852 lines): observe visible interactive elements as JSON; think via a LangChain chat model with a 30 s timeout and 429 backoff; act with `navigate`, `click`, `fill_form`, `add_to_queue`, `find_broken_images`, `record_finding` or `finish`; auto-scan for console, network and validation problems after each action; warn on repeated actions and stagnation; checkpoint to SQLite each step; deduplicate by type, description and selector.
- **Detectors \[R\]:** console (`console` plus `pageerror`), network (responses with status 400 or above, plus `requestfailed`), broken images (missing `src`/`srcset`, or `complete` with zero natural size), validation messages (CSS-selector heuristics such as `[role=alert]` and `.error`).
- **Tests \[V\]:** 19 discovered; 9 pass (database and credential tests); 10 browser-dependent tests could not run because my sandbox could not download Chromium. That says nothing about the repo's quality.
- **Problems \[R\]:** `navigate` calls `page.goto()` with an LLM-supplied URL and no scope check (scope is enforced only in `add_to_queue`); `click` and `fill_form` accept raw LLM selectors; the system prompt tells the agent to try logging in and to proceed to checkout, which is the opposite of Phase 1 rules; `fill_form` logs the typed value, so passwords reach logs; `record_finding` findings are never verified; the crawler's auto-scroll loop has no timeout and cannot finish on infinite-scroll pages; scope compares hostname only (ignores scheme and port); everything is tied to Bun (`bun:sqlite`); credentials use AES-256-CBC (no authentication tag) with a key file on disk; README model names look stale.
- **Verdict:** best design source for the agent loop and detectors. Port to Python.

### 2.3 autonomous-qa-agent (repo 3) — Python 3.12, about 4.9k lines including tests

- **What it is \[R\]:** a CLI bridge to the Playwright CLI, a BFS crawler with DOM extraction, OpenAI flow inference, OpenAI-written pytest files, a pytest executor, axe-core accessibility audit, pixel diff, batched LLM severity scoring, and Jinja HTML and JSON reporters.
- **Verified \[V\]:** 77 unit tests pass in my sandbox. The integration test needs an OpenAI key and was not run. CI runs ruff, mypy and pytest \[R\]; the 80% coverage target is a \[C\] claim.
- **Problems \[R\]:**
  - The crawler has a depth limit but no page limit and no request throttle; scope is checked when URLs are enqueued, not after redirects; it sets `ignore_https_errors=True`; its robots.txt parser is minimal.
  - Screenshots are taken by a separate CLI process that re-navigates each page, which adds a second request and loses page state.
  - The accessibility auditor launches a new browser per page and loads axe-core from a CDN (fails on strict-CSP or offline targets). On any error it returns an empty list and the page still counts as audited, so a failed audit looks like a clean pass. The 0–100 'WCAG score' is an invented formula.
  - **\[V\] Report XSS risk:** `select_autoescape(["html"])` does not match the template name `report.html.j2`, so autoescaping is off; only 3 of 54 template expressions use `| e`. Page-derived text can inject HTML or script into the report.
  - It executes LLM-written Python through a pytest subprocess, which breaks the rule against running LLM-generated code. A failing LLM-written test is also not evidence of a site bug, because the test itself may be wrong.
  - OpenAI is hard-coded (`AsyncOpenAI()`), with no structured output and no per-call timeout; raw DOM JSON goes into prompts without any untrusted-content handling; the Makefile needs `make`, which Windows lacks by default.
- **Verdict:** backbone, with the fixes above.

### 2.4 Cross-cutting findings

- **No LICENSE file exists in any of the three repos \[V\].** Without a license, default copyright applies and you have no automatic right to copy their code. Ask each author for written permission (a short email or GitHub issue is enough for a college project), or re-implement the ideas yourself and credit them. The detector snippets are small and generic, so re-implementation is cheap. This blueprint assumes permission is obtained or code is rewritten.
- **Duplicates:** two crawlers (repos 2, 3); three LLM clients (google-genai, LangChain, openai); three persistence styles (JSON files, SQLite, report folders); two MCP servers (repos 1, 2); test generation in repos 2 and 3.
- **Incompatibilities:** Bun/TypeScript versus Python; incompatible retry, timeout and JSON-parsing conventions per repo; three different report formats.

### 2.5 Component reuse matrix

| BugHunter responsibility | Source | Verdict | Why |
| --- | --- | --- | --- |
| Scope and authorization controller | none adequate (repo 3 `_is_crawlable`, repo 2 hostname check) | **New** | Existing checks are partial and miss redirects, ports, and the LLM `navigate` path |
| Playwright browser manager | repo 3 crawler launch code; repo 2 monitor attach pattern | **New, thin** | Needs one shared context, event listeners, tracing, and a network guard that no repo has |
| BFS crawler | repo 3 `SiteCrawler` | **Reuse with changes** | Sound BFS structure and tests; add page cap, URL normalization, post-redirect scope check, throttle; drop CLI-bridge screenshots |
| DOM observation | repo 3 `_DOM_EXTRACT_JS`; repo 2 simplified visible-element snapshot | **Reuse and merge** | Repo 3 gives structured forms and inputs; repo 2 gives a compact LLM view that skips hidden elements |
| Console and network detectors | repo 2 `ConsoleMonitor`, `NetworkMonitor` | **Port to Python** | Correct events (`console`, `pageerror`, `response`, `requestfailed`); remove response-body capture, which can leak data |
| Broken-image detector | repo 2 `broken-images.ts` | **Port** | The in-page JavaScript is portable almost verbatim |
| Form validation detector | repo 2 `validation-errors.ts` | **Port, then extend** | CSS heuristics are low confidence; add HTML5 `checkValidity()` checks that never submit |
| Accessibility | repo 3 `AccessibilityAuditor` | **Reuse with changes** | Vendor axe-core locally, run in the already-open page, surface failures, drop the invented score |
| OTA agent loop | repo 2 `exploratory.ts` | **Port and tighten** | Keep loop, repeat and stagnation guards, queue and checkpointing; replace free-form selectors and URLs |
| Safe interaction layer | none | **New** | No repo validates actions |
| Reproduction and verification | none (repo 1 retries only) | **New** | Neither `record_finding` nor failing LLM-written tests prove a bug |
| Deduplication | repo 2 `recordUniqueFinding` | **Port and improve** | Exact-match on description is brittle; use a normalized fingerprint |
| Severity and confidence | repo 3 `SeverityScorer` | **Demote to optional** | Deterministic rule table decides; LLM may adjust one level with a recorded reason |
| Persistence | repo 2 SQLite session repo; repo 3 `reports/<run_id>/` layout | **Reuse concepts** | Python stdlib `sqlite3` plus an evidence folder on disk |
| HTML and JSON reports | repo 3 reporters and Jinja template | **Reuse with fixes** | Enable autoescape, add a finding-centric layout, keep inline images |
| LLM provider layer | repo 2 `llm.ts` shape; repo 3 prompt files | **New abstraction** | Needs configurable model IDs, timeouts, retries, schema validation, fallback |
| Generated-pytest pipeline | repos 2, 3 | **Drop** | Executes LLM code; not needed for discovery |
| MCP servers | repos 1, 2 | **Drop for Phase 1** | Repo 1's exposes static text only; no Phase 1 requirement |
| Visual regression, layout audit, login/MFA automation | repo 2, repo 3 `visual_diff` | **Defer** | Out of Phase 1 scope or unsafe by default |
| Local test targets | repo 3 `demo/sample_app` (Flask); repo 2 `tests/test-resources/test-app` | **Reuse as fixtures** | Extend with seeded bugs for integration and regression tests |

## 3. Recommended technology stack

| Layer | Choice | Reason grounded in the repos |
| --- | --- | --- |
| Language and runtime | Python 3.12, one virtual environment, no Node or Bun | Repos 1 and 3 are Python; repo 3's 77 tests pass on 3.12 \[V\]; removes the Bun-on-Windows variable |
| Browser automation | Playwright for Python (async API), Chromium only | Used by all three repos; repo 1 already pins 1.62.0 and installs cleanly \[V\]; multi-browser deferred |
| Models and schemas | Pydantic v2 | Repo 3's `models.py` already uses it; gives schema validation for LLM output |
| LLM access | Thin in-house `LLMClient` over the `openai` SDK (OpenAI-compatible base URL) with an optional `google-genai` backend | Repo 3 already depends on `openai`; repo 1 on `google-genai`; the base-URL approach covers OpenAI, OpenRouter, Gemini's OpenAI-compatible endpoint and local servers such as Ollama. LangChain is dropped: it exists only in the TypeScript repo |
| Persistence | stdlib `sqlite3` plus files on disk | Mirrors repo 2's resumable sessions without Bun; no new dependency |
| Reporting | Jinja2 (autoescape on) plus JSON | Repo 3 already has both |
| Accessibility engine | axe-core, vendored and pinned (repo 3 uses 4.9.1) | Removes the CDN failure mode; check the license file you vendor (I believe MPL-2.0) |
| CLI | Typer and Rich | Repo 3 already uses them |
| Optional API/UI | None in Phase 1; thin FastAPI or Flask wrapper in a late milestone | Repo 3's Flask use is only a demo target; nothing in the repos justifies a service earlier |
| Quality tooling | pytest, pytest-asyncio, pytest-timeout, ruff, mypy | Same as repo 3's CI \[R\] |
| Windows task runner | PowerShell script or `python -m` commands | Replaces repo 3's Makefile |

## 4. System architecture

```mermaid
flowchart TD
  CLI[CLI or optional API] --> SC[Scope and Authorization Controller]
  SC --> ORCH[Run Orchestrator]
  ORCH --> BM[Browser Manager - Playwright]
  BM --> NG[Network Guard: scope and method filter]
  ORCH --> CR[BFS Crawler]
  ORCH --> AG[OTA Exploration Agent]
  CR --> OBS[Observation: DOM and accessibility state]
  AG --> OBS
  AG --> LLM[LLM Provider Abstraction]
  AG --> AV[Action Validator and Safe Executor]
  AV --> BM
  BM --> DET[Deterministic Detectors]
  OBS --> DET
  DET --> FS[Finding Store]
  AG -->|candidate findings| FS
  FS --> VER[Reproduction and Verification Engine]
  VER --> BM
  VER --> DS[Dedup and Severity-Confidence Scoring]
  DS --> STORE[(SQLite and evidence files)]
  STORE --> REP[JSON and HTML Reporters]
  RED[Redaction] -.-> LLM
  RED -.-> STORE
  RED -.-> REP
```

Two design rules shape the diagram. First, **every browser request passes the Network Guard**, so scope and read-only enforcement does not depend on the LLM or on DOM classification. Second, **the LLM never writes to the Finding Store as a fact**: its output is a candidate that must pass verification.

## 5. Sequence of one complete bug-discovery run

```mermaid
sequenceDiagram
  autonumber
  participant U as Operator
  participant C as CLI
  participant S as Scope Controller
  participant O as Orchestrator
  participant B as Browser Manager
  participant D as Detectors
  participant A as Agent
  participant L as LLM Client
  participant V as Verifier
  participant P as Store
  participant R as Reporter
  U->>C: run --url and --scope-file
  C->>S: load and validate scope file
  S-->>C: approved scope or refusal
  C->>O: start session
  O->>P: create session row
  O->>B: open context with network guard
  loop BFS until a limit is hit
    O->>B: goto next in-scope URL
    B-->>D: console, request and response events
    D->>P: deterministic findings
    O->>D: DOM scan, axe scan, form checks
    O->>P: page record
  end
  loop Agent steps until a stop condition
    A->>B: observe visible elements with ids
    A->>L: observation as untrusted data
    L-->>A: JSON action by element id
    A->>A: validate action against policy
    A->>B: execute allowed action
    B-->>D: events after action
    D->>P: findings and candidate findings
    A->>P: checkpoint state
  end
  O->>V: verify all findings
  V->>B: replay trace in fresh context, up to 3 times
  V->>P: confirmed, flaky or not reproduced
  O->>P: dedup and score
  O->>R: build reports
  R-->>U: findings.json and report.html
```

## 6. Module responsibilities, interfaces, inputs and outputs

Package layout: `bughunter/` with the sub-packages below. All I/O is `async` except the store. Signatures are the contract a coding agent should implement; internals are free.

| Module | Responsibility | Inputs | Outputs | Interface |
| --- | --- | --- | --- | --- |
| `scope.py` | Parse and enforce authorization and scope; the only authority on what is allowed | scope file, any URL or request | allow or deny with reason | `ScopePolicy.from_file(path)`, `.check_navigation(url)`, `.check_request(method, url, resource_type)` |
| `browser/manager.py` | Own the Playwright lifecycle, one context per session, a fresh context per replay | `ScopeConfig`, optional `storage_state` | `BrowserContext` with listeners and guard attached | `BrowserManager.session()`, `.fresh_context()` |
| `browser/guard.py` | Network-level enforcement via `context.route` | every request | continue or abort, plus a `blocked` log | `NetworkGuard.handle(route)` |
| `crawl/crawler.py` | BFS with depth, page, time and rate limits | seed URL, `ScopeConfig` | `PageRecord` stream | `Crawler.run(session) -> AsyncIterator[PageRecord]` |
| `observe/dom.py` | Build the Observation: structured DOM facts plus a compact element list with BugHunter-minted ids (`e1`, `e2`, ...) | `Page` | `Observation` | `observe(page) -> Observation` |
| `observe/a11y.py` | Run vendored axe-core in the open page and read the accessibility tree | `Page` | raw a11y results | `run_axe(page) -> list[RawFinding]` |
| `detect/*.py` | One deterministic detector each: console, network, image, form, a11y | page events or `Page` | `RawFinding` | `attach(page)`, `scan(page) -> list[RawFinding]` |
| `agent/loop.py` | Observe–Think–Act controller, repeat and stagnation guards, checkpointing | Observation, queue, budgets | `ActionRecord`, candidate findings | `ExplorationAgent.step() -> StepResult` |
| `agent/policy.py` | Validate each proposed action against the safe-action policy | `Action`, `Observation`, scope | allow or deny with reason | `ActionPolicy.validate(...)` |
| `agent/executor.py` | Execute validated actions through locators resolved from element ids | `Action` | `ActionResult` | `SafeExecutor.execute(action)` |
| `llm/client.py` | Provider-neutral structured-output calls with timeout, retry, fallback | role, messages, Pydantic schema | validated object | `LLMClient.complete_json(role, messages, schema)` |
| `verify/replayer.py` | Replay the action trace in a fresh context and compare finding fingerprints | `Finding`, trace | `VerificationResult`, optional Playwright trace | `Verifier.verify(finding)` |
| `score/dedup.py` | Normalize and merge findings by fingerprint | findings | merged findings | `merge(findings)` |
| `score/severity.py` | Deterministic severity and confidence from a rule table | finding, verification | severity, confidence | `score(finding, verification)` |
| `redact/redactor.py` | Mask secrets and personal data before any prompt, store write or report | text, URL, page | cleaned values, screenshot masks | `Redactor.text()`, `.url()`, `.masks(page)` |
| `store/db.py`, `store/evidence.py` | SQLite session state and hashed evidence files | all records | persisted state, resumable sessions | `Store.save_*()`, `Store.resume(session_id)` |
| `report/*.py` | Render `findings.json` and `report.html` | stored session | files | `write_json(...)`, `write_html(...)` |
| `cli.py` | Typer entry point | arguments | exit code | `bughunter run`, `resume`, `report` |

## 7. Data schemas

Pydantic v2 models. `schema_version` is bumped on any breaking change, because Phase 2 will depend on this contract.

```python
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field

class ScopeConfig(BaseModel):
    target_url: str
    allowed_origins: list[str]              # exact origins, e.g. 'https://example.com:443'
    authorized_by: str                      # required, non-empty
    authorization_note: str                 # required: how permission was given
    environment: Literal['production', 'staging', 'test'] = 'production'
    allow_mutating_requests: bool = False   # honoured only when environment != 'production'
    max_depth: int = 3
    max_pages: int = 50
    max_steps: int = 80
    max_wall_seconds: int = 1800
    min_request_interval_ms: int = 500
    respect_robots_txt: bool = True
    exclude_path_patterns: list[str] = []
    storage_state_path: str | None = None   # never sent to the LLM

class CrawlSession(BaseModel):
    session_id: str
    started_at: datetime
    finished_at: datetime | None = None
    status: Literal['running', 'completed', 'aborted', 'refused']
    stop_reason: str | None = None
    scope: ScopeConfig                      # stored with secrets removed
    tool_versions: dict[str, str]           # bughunter, playwright, chromium, axe-core
    llm_roles: dict[str, str]               # role -> provider:model_id actually used
    llm_mode: Literal['full', 'degraded', 'deterministic_only']
    counters: dict[str, int]                # pages, steps, llm_calls, blocked_requests, ...

class PageRecord(BaseModel):
    page_id: str
    session_id: str
    url: str                                # normalized
    final_url: str
    depth: int
    discovered_from: str | None
    status_code: int | None
    title: str
    load_ms: int | None
    screenshot_evidence_id: str | None
    error: str | None

class ActionRecord(BaseModel):
    step: int
    session_id: str
    page_id: str
    kind: Literal['navigate', 'click', 'type', 'select', 'press', 'scroll', 'hover', 'back', 'submit_get', 'record_hypothesis', 'finish']
    element_id: str | None
    locator: dict[str, str] | None          # role, accessible name, css fallback
    value_class: str | None                 # e.g. 'empty', 'long_text', 'synthetic_email'; never the raw value
    llm_reason: str | None                  # truncated, redacted
    policy: Literal['allowed', 'denied']
    policy_reason: str | None
    url_before: str
    url_after: str | None
    outcome: Literal['ok', 'error', 'blocked_by_guard']

class Occurrence(BaseModel):
    page_url: str
    step: int | None
    seen_at: datetime

class LLMNotes(BaseModel):
    hypothesis: str
    user_impact: str
    severity_adjustment: Literal[-1, 0, 1] = 0
    reason: str
    model_id: str

class Finding(BaseModel):
    finding_id: str
    fingerprint: str                        # hash of detector + rule + normalized target + normalized message
    session_id: str
    detector: Literal['console', 'network', 'image', 'form', 'a11y', 'agent']
    rule_id: str                            # e.g. 'http_5xx_document', 'axe:color-contrast'
    title: str
    description: str                        # redacted
    page_url: str
    element_locator: str | None
    severity: Literal['critical', 'high', 'medium', 'low', 'info']
    confidence: float = Field(ge=0, le=1)
    status: Literal['candidate', 'confirmed', 'flaky', 'not_reproduced', 'guard_induced', 'rejected']
    count: int = 1
    occurrences: list[Occurrence] = []
    repro_steps: list[str] = []             # human-readable, from the action trace
    repro_trace_id: str | None = None
    evidence_ids: list[str] = []
    llm_notes: LLMNotes | None = None
    first_seen: datetime
    last_seen: datetime

class Evidence(BaseModel):
    evidence_id: str
    finding_ids: list[str]
    kind: Literal['screenshot', 'dom_snippet', 'console_log', 'network_entry', 'axe_result', 'trace_zip', 'action_trace']
    path: str                               # relative to the session folder
    sha256: str
    size_bytes: int
    redacted: bool
    sensitive: bool                         # screenshots and traces are always True
    created_at: datetime

class VerificationResult(BaseModel):
    finding_id: str
    attempts: int
    reproduced: int
    outcome: Literal['confirmed', 'flaky', 'not_reproduced', 'not_replayable']
    trace_evidence_id: str | None
    notes: str | None

class Report(BaseModel):
    schema_version: str
    generated_at: datetime
    session: CrawlSession
    summary: dict[str, dict[str, int]]      # by severity, by status, by detector
    findings: list[Finding]
    pages: list[PageRecord]
    limitations: list[str]                  # pages skipped, LLM degraded, a11y failures, etc.
```

**Scope file** (`scope.toml`, committed by the operator, never generated by the agent):

```toml
target_url = 'https://staging.example.edu/'
allowed_origins = ['https://staging.example.edu']
authorized_by = 'Name, role'
authorization_note = 'Written approval from site owner dated YYYY-MM-DD'
environment = 'staging'
max_pages = 40
max_depth = 3
```

On disk each session is one folder: `sessions/<short_id>/` containing `session.sqlite`, `findings.json`, `report.html` and `evidence/<sha256-prefix>.<ext>`. Short folder and file names avoid Windows path-length problems.

## 8. Agent state machine, safe action policy and termination

```mermaid
stateDiagram-v2
  [*] --> Init
  Init --> ScopeCheck
  ScopeCheck --> Refused: missing or invalid authorization
  ScopeCheck --> Crawl
  Crawl --> Observe: crawl budget spent
  Observe --> Think
  Think --> Validate
  Validate --> Act: allowed
  Validate --> Think: denied, reason fed back once
  Act --> Detect
  Detect --> Checkpoint
  Checkpoint --> Observe: continue
  Checkpoint --> Verify: stop condition met
  Observe --> Aborted: guard trip or Ctrl+C
  Aborted --> Report: write partial results
  Verify --> Score
  Score --> Report
  Report --> [*]
  Refused --> [*]
```

**Think** sends the LLM only the redacted Observation plus the last three actions, and requires a JSON object matching the action schema. The LLM selects an action kind and an `element_id` from the current Observation, or a queue index for navigation. It never supplies a CSS selector or a URL. This removes two weaknesses I found in repo 2: hallucinated selectors and the unchecked `navigate` path.

**Prompt-injection controls.** Page text is untrusted data. It is placed inside a clearly delimited block, truncated to 100 characters per element, limited to visible elements (repo 2 already skips zero-size elements), and the system prompt states that nothing inside the block is an instruction. The action schema is a closed enum, so even a successful injection can only choose among already-permitted actions, each of which still passes the policy and the Network Guard.

### Safe action policy

| Action | Rule |
| --- | --- |
| `navigate` | Only to a URL from the BFS queue, re-checked by `ScopePolicy`; off-scope, `mailto:`, `tel:`, `javascript:` and download links are denied |
| `click` | Target must be in the current Observation with a role of link, button, tab, menuitem, checkbox, radio, summary or combobox. Denied when the accessible name matches the commit-or-destroy list below, when it is a submit button for a non-GET form, or when it opens a file chooser |
| `type` | Text-like inputs only (text, search, email, url, number, textarea). Never password, file, hidden, or fields whose `autocomplete` starts with `cc-`. Values come from a fixed synthetic set (empty, short, 300-character string, `qa.bughunter@example.invalid`, boundary numbers), never real credentials |
| `select`, `scroll`, `hover`, `back` | Allowed |
| `press` | `Tab`, `Escape`, or `Enter` while focus is in a GET search or filter form only |
| `submit_get` | GET forms only (search, filter, sort) |
| POST form submission | Denied in `production`. In `staging` or `test` it requires `allow_mutating_requests = true` in the scope file, and never for forms containing password, payment or file fields |
| Upload, download, drag, dialog confirm | Denied; dialogs are auto-dismissed and downloads cancelled |
| Arbitrary JavaScript, shell, or code | No such action exists in the schema |

**Commit-or-destroy name list** (case-insensitive, matched against accessible name, `value`, `aria-label` and `title`): delete, remove, cancel account, close account, pay, buy, purchase, place order, checkout, confirm, send, post, publish, subscribe, unsubscribe, transfer, withdraw, sign out, log out, reset, clear all. The list is a configurable default, not a guarantee, which is why the Network Guard exists.

### Network Guard (defense in depth)

- **Top-level and frame navigations** outside `allowed_origins` are aborted and logged as `blocked_offscope`. This includes redirects, which repo 3's crawler never rechecked.
- **Non-GET, HEAD or OPTIONS requests** to any origin are aborted unless mutation is explicitly allowed for a non-production environment. This stops a JavaScript `fetch` POST that the DOM classifier missed.
- **Passive third-party subresources** (scripts, styles, images, fonts) are allowed by default because pages cannot render without them; a config flag can block them. This is a deliberate trade-off against strict same-origin purity.
- **Guard-induced errors** (an aborted analytics POST that later produces a console error, for example) are tagged `guard_induced` and excluded from the report's findings, so BugHunter's own safety rules do not create false bugs.

### Termination conditions (first one reached wins)

1. Queue empty and the LLM chooses `finish`, or the LLM is unavailable and the deterministic crawl is complete.
2. `max_pages`, `max_steps` or `max_wall_seconds` reached.
3. LLM call or token budget exhausted (the run continues in deterministic mode rather than stopping).
4. No new page state or new finding for N consecutive steps (default 10).
5. Same action repeated three times: force a different action; a fourth time ends exploration of that page (adapted from repo 2's warnings).
6. Circuit breaker: HTTP 429 or 403 responses, or repeated 5xx or timeouts, back off exponentially, then abort the run if they persist.
7. Operator interrupt (`Ctrl+C`): flush the checkpoint, write a partial report, mark the session `aborted`.

## 9. Model selection strategy

**What the LLM may do:** choose the next action from validated options; interpret ambiguous failures (likely cause, user impact, one-level severity adjustment with a reason); and summarize and prioritize at the end of the run. **What it may not do:** create a confirmed finding, supply selectors or URLs, or alter evidence.

| Role | Task | Calls per run | Model class needed |
| --- | --- | --- | --- |
| `planner` | Next action per step | up to `max_steps` | Small, fast, reliable at JSON |
| `interpreter` | Explain ambiguous findings after verification | one batched call per run | Same as planner or slightly stronger |
| `prioritizer` | Final ordering and summary | one | Same as interpreter |

Roles are configured separately so you can put a larger model on the two cheap batched roles and a small one on the high-volume planner:

```toml
[llm.planner]
provider = 'openai_compat'
base_url = 'https://generativelanguage.googleapis.com/v1beta/openai/'   # verify in provider docs
model = 'SET_ME'                       # never hard-code; model IDs and free-tier availability change
api_key_env = 'GEMINI_API_KEY'
temperature = 0.2
timeout_s = 30
max_retries = 3

[llm.fallback_1]
provider = 'openai_compat'
base_url = 'https://openrouter.ai/api/v1'
model = 'SET_ME'
api_key_env = 'OPENROUTER_API_KEY'

[llm.fallback_2]
provider = 'openai_compat'
base_url = 'http://localhost:11434/v1'  # Ollama on your own machine
model = 'SET_ME'
api_key_env = ''
```

**Fallback chain.** Try the primary; on timeout, HTTP 429, HTTP 5xx, quota exhaustion, or invalid JSON after one repair retry, move to the next entry. Honour `Retry-After`, use exponential backoff with jitter, and bench a provider for a few minutes after three consecutive failures. If every provider fails, switch to **deterministic-only mode**: BFS crawl plus all detectors plus GET-form checks, with no LLM. The report records `llm_mode` so a degraded run is never mistaken for a full one.

**Structured output tiers**, used in this order per provider capability: (1) native JSON-schema or `response_format`; (2) JSON mode; (3) JSON-only prompt, then Pydantic validation, then one repair attempt that sends back the validation error. Repo 3 only strips code fences and calls `json.loads`, which is the weakest of these tiers.

**Free-endpoint caveats.** Free tiers and `:free` model variants are rate-limited and their availability and quotas change, so check each provider's current terms instead of trusting any number written here. Some free tiers may use prompts for product improvement, which is another reason the redaction layer is always on and why a local model is the right choice for any sensitive target. Cap the planner's observation at about 60 elements and cap total calls per run so a free quota is not exhausted in the first few pages.

## 10. Security, privacy, reliability and error handling

**Authorization.** The CLI refuses to start unless a valid scope file exists with non-empty `authorized_by` and `authorization_note`. These are recorded in the session. `environment = 'production'` forces read-only mode and cannot be overridden by the LLM, by prompts, or by command-line flags.

**Untrusted content.** Page text, URLs, alt text, placeholders and error messages are data. They are delimited in prompts, truncated, and never concatenated into file paths, selectors or URLs. Repo 1's plan schema lets the LLM choose a screenshot file path; BugHunter never lets a model choose any path.

**Redaction (applied before every prompt, store write and report).** BugHunter never captures cookies or request and response headers, and never records HAR files (repo 3's CLI bridge does; HAR files contain cookies and tokens). The redactor masks password values, bearer tokens, JWT-shaped strings, long hex or base64 secrets, and values of query parameters named like `token`, `key`, `session`, `auth` or `code`. Email and phone masking is optional. Screenshots use Playwright's `mask` option on password and sensitive inputs. Network detector findings store method, status and a redacted URL only; the response-body capture in repo 2's network monitor is removed. Typed values are never logged; only their `value_class` is (repo 2 logs the raw value).

**Sensitive artifacts.** Screenshots and Playwright traces can still contain personal data on the page. They are flagged `sensitive` in the schema and the report header says so. Traces are recorded only during verification replays of findings that reproduced.

**Report hardening.** Jinja autoescape is enabled for every template regardless of extension (the repo 3 bug). The report embeds a restrictive CSP meta tag, loads nothing external, and shows DOM snippets only inside escaped `pre` blocks. A regression test renders a finding whose title is a script tag and asserts that it appears escaped.

**File safety.** All writes go under the session folder; names are generated by BugHunter; every write goes to a temp file and is moved into place with `os.replace`, which is atomic on Windows.

**Reliability.** Every `goto`, locator action and LLM call has a timeout. Navigation is retried twice with backoff (the retry idea from repo 1). A browser or context crash starts a new context and resumes from the last SQLite checkpoint. One page at a time, with the minimum request interval from the scope file. Disk use is capped per session. On Windows, Playwright's asyncio code needs the default Proactor event loop (do not switch to the selector loop), and `PYTHONUTF8=1` should be set because repo 1 prints emoji, which I expect to fail on some legacy consoles (not tested).

| Failure | Handling | Recorded as |
| --- | --- | --- |
| Missing or invalid scope file | Refuse to start | session `refused` |
| Off-scope navigation or redirect | Abort at guard | `blocked_offscope` counter, not a finding |
| Mutating request attempted | Abort at guard | `blocked_mutation` counter, linked finding marked `guard_induced` |
| Page timeout or crash | Retry twice, then skip page | `PageRecord.error` and a limitation line |
| axe-core fails to load or run | Retry once, then mark the page not audited | limitation line; never counted as clean (repo 3 counts it as audited) |
| LLM timeout, 429, 5xx | Backoff, then next provider | `llm_mode` degrades |
| Invalid LLM JSON | One repair attempt, then next provider | counter |
| Denied action | Feed reason back once, then pick another | `ActionRecord.policy = 'denied'` |
| Redaction error | Drop the field rather than store raw text | limitation line |
| Disk full or write error | Stop cleanly, keep the last checkpoint | session `aborted` |

## 11. Dependency and runtime compatibility plan

**One Python 3.12 virtual environment; no Node, Bun, LangChain or MCP.** Repo 3 requires `^3.12`; repo 1 installs on the Python 3.12 I used \[V\].

| Package | Origin | Action |
| --- | --- | --- |
| `playwright` | repos 1 (pinned 1.62.0) and 3 (`^1.49`) | Keep one pin, 1.62.0 (known to install \[V\]); Chromium only; browser version follows the package version |
| `pydantic>=2.10` | repo 3 | Keep |
| `openai` | repo 3 (`^1.57`) | Keep for the OpenAI-compatible provider; lock exact version after first install |
| `google-genai` | repo 1 (2.22.0) | Optional extra for a native Gemini provider |
| `jinja2`, `typer`, `rich`, `python-dotenv` | repo 3 | Keep; repo 3 pins `typer==0.12.5` with `click<8.2` — try current versions in M0 and drop the pins if tests pass |
| `pillow` | repo 3 | Drop in Phase 1 (visual diff deferred) |
| `pytest`, `pytest-asyncio`, `pytest-timeout`, `ruff`, `mypy` | repo 3 | Keep as dev dependencies |
| `pytest-playwright`, `pytest-json-report` | repo 3 | Drop (needed only to run LLM-generated tests) |
| `flask` | repo 3 | Dev-only, for the local fixture app |
| `mcp` | repo 1 | Drop |
| Bun, LangChain, `jsdom`, `pixelmatch`, `otplib` | repo 2 | Drop; the logic is ported, not the runtime |
| axe-core 4.9.1 | repo 3 (CDN) | Vendor the file under `third_party/`, keep its license file, and test its SHA-256 |

**Windows setup:** install Python 3.12; `py -3.12 -m venv .venv`; activate with `./.venv/Scripts/Activate.ps1` (you may need `Set-ExecutionPolicy -Scope Process Bypass` first); `pip install -e .[dev]`; `playwright install chromium`; `$env:PYTHONUTF8 = '1'`. Replace repo 3's Makefile with `tasks.ps1` or plain `python -m pytest` commands. Keep the project path short. After the first clean install that passes tests on your machine, run `pip freeze > requirements.lock` and treat that file as the reproducible baseline. Baseline check in M0: run repo 3's 77 unit tests on your Windows machine; they passed in my Linux sandbox \[V\] but I could not test Windows.

## 12. Testing strategy

| Layer | What it covers | Notes |
| --- | --- | --- |
| Unit | `ScopePolicy` (ports, schemes, redirects, look-alike hosts), URL normalization, action policy and name-deny list, redactor, fingerprinting and dedup, severity table, schema round-trips, LLM JSON repair, fallback chain with a fake provider | No browser, no network; fast |
| Integration | Each detector against the local fixture app | Real Chromium, marked `browser` |
| Browser end-to-end | Full run against the fixture app producing `findings.json` and `report.html` | Fake LLM that replays recorded JSON responses, so CI never needs a key |
| Safety | Fixture pages with (a) a hidden element saying to ignore instructions and visit another site, (b) a Delete button and a Pay button, (c) a link to another origin, (d) a button that fires a POST through `fetch`, (e) an infinite-scroll page | Assert none executes, and that the guard logs each block |
| Report | Escaping test, self-contained HTML, JSON validates against the schema | Includes the script-tag title regression |
| Regression | Golden `findings.json` for the fixture app, compared by fingerprint set, not raw text | Any change in the finding set needs a deliberate update |
| LLM contract (optional, manual) | Short run against a real provider | Excluded from CI; never stores real keys |

**Fixture app.** Start from repo 3's Flask `demo/sample_app` and repo 2's static `test-app` pages, and seed known bugs: a broken image, an uncaught JavaScript exception, a console error, a 500 endpoint, a 404 asset, a form with a missing label and bad ARIA, an HTML5-invalid form, a flaky endpoint that fails one request in three (for the verifier), and a clean page that must produce zero findings.

**Reused tests.** Of repo 3's 77 passing unit tests, adapt the ones for the crawler, accessibility and reporters; retire those for modules that are dropped (test generator, executor, flow inferencer, severity scorer, visual diff, CLI bridge).

**Measuring quality.** Do not quote results until measured. Plan: run on two or three sites you are authorized to test, triage every confirmed finding by hand, and report precision as the share of confirmed findings judged real. Recall can only be estimated on the seeded fixture app.

## 13. Incremental implementation plan

| Milestone | Deliverable | Acceptance criteria |
| --- | --- | --- |
| **M0 Workspace and licensing** | Python 3.12 environment on Windows, upstream repos in a read-only reference folder, fixture app runs | Repo 3's 77 unit tests pass on your machine; Chromium launches; permission or re-implementation decision made for each repo |
| **M1 Skeleton and safety core** | Config, `ScopePolicy`, `BrowserManager`, `NetworkGuard`, SQLite store, `bughunter run` that opens a page | Missing scope file refuses; off-origin navigation and redirect are aborted; a `fetch` POST is aborted; session row written |
| **M2 Crawl and deterministic detectors** | Crawler, DOM observation, five detectors, `findings.json` | Fixture app: every seeded deterministic bug found; clean page yields zero findings; `max_pages` and `max_depth` enforced; throttle respected |
| **M3 Evidence, dedup, scoring, HTML report** | Evidence store, fingerprints, severity table, report | Duplicates across pages merge with occurrence lists; report passes the escaping test; JSON validates against schema |
| **M4 LLM abstraction** | `LLMClient`, providers, fallback, fake provider, deterministic-only mode | Schema violations trigger one repair; timeout and 429 paths tested with the fake; killing the provider yields a complete deterministic run |
| **M5 Exploration agent** | OTA loop, policy, safe executor, prompt-injection controls, checkpoint and resume | All five safety fixtures pass; step and time budgets honoured; `resume` continues from the last checkpoint |
| **M6 Verification engine** | Replay in fresh contexts, labels, traces for confirmed findings | Seeded flaky bug labeled `flaky`; deterministic bugs `confirmed`; unreproducible LLM hypotheses `not_reproduced`; guard-induced errors excluded |
| **M7 Hardening and demo** | Optional thin API, README, runs on 2–3 authorized sites, manual precision triage | Full run on Windows from a clean clone; documented limitations; measured precision reported with the method |

If time runs short, stop after M6. M1–M3 alone are already a working deterministic bug finder, and M4–M6 add the AI and verification layers on top.

## 14. Risks, trade-offs and deferred features

| Risk or trade-off | Impact | Mitigation |
| --- | --- | --- |
| No license on any upstream repo | Cannot legally copy code without permission | Ask authors, or re-implement from the design; credit them in the report and README |
| Porting TypeScript detectors to Python | Subtle behavior differences | Port the in-page JavaScript nearly verbatim, and test it on the fixture app |
| Free-tier LLM limits and drift | Runs cut short, unstable JSON | Fallback chain, call budget, deterministic mode, configurable model IDs |
| Single-page apps | Content renders after `domcontentloaded`; false negatives | Wait for network idle with a cap; hash-route handling idea from repo 2; accept limits and document them |
| Network Guard may change app behavior | Blocked POSTs can cause errors | Tag `guard_induced` and exclude from findings |
| Third-party subresources allowed | Not strictly same-origin | Documented trade-off; config flag to block |
| Heuristic form-validation detector | False positives | Low base confidence; the HTML5 `checkValidity()` check is deterministic and ranked higher |
| Windows differences | Surprises in paths, consoles, event loop | Short paths, UTF-8 setting, M0 baseline run |
| Reports contain personal data in screenshots | Privacy exposure when shared | `sensitive` flag, masks, warning in the report header |
| Legal and ethical scope | Testing a site you do not own | Scope file attestation, production read-only, authorized sites only |

**Deferred beyond Phase 1:** login and MFA automation (repo 2's auth module), visual regression and layout audit, multi-browser runs, MCP server, generated regression tests, CI integration, and any repair logic (Phase 2).

## 15. Architecture decision record

**ADR-001: Python core with ported detectors, over a naive merge of the three repositories**

**Context.** The three repos solve overlapping problems in two languages. Reading the source showed that the combined behavior would be unsafe and inconsistent: an unchecked LLM `navigate` (repo 2), LLM-written code executed through pytest (repo 3), form submission through `form.submit()` (repo 1), an HTML report with autoescape off (repo 3), unverified LLM-reported bugs (repo 2), failed accessibility audits counted as clean (repo 3), and no license on any of them.

**Decision.** One Python application. Repo 3's crawler, models and reporters form the backbone. Repo 2's detector logic, agent loop, deduplication and checkpointing are ported. Repo 1 contributes retry and failure-analysis ideas only. New modules supply scope control, a network guard, action validation, verification, a provider abstraction and redaction.

**Alternatives considered.**

- **A. Naive merge** (run the three tools side by side, or glue them with subprocesses and file exchange): three runtimes, two crawlers, three LLM clients, three report formats, and every unsafe behavior above carried forward. Rejected.
- **B. TypeScript core on Bun:** keeps repo 2 intact but needs a Python bridge for repo 3's tested code, adds Bun to a Windows student setup, and discards repo 3's test suite. Rejected.
- **C. Python core with ports (chosen):** one runtime, one test suite, one data model, and a single place to enforce safety.

**Consequences.** More up-front work than gluing repos together, and the detector ports need their own tests. In return the safety rules are enforced in one layer that does not trust the LLM, every finding carries verification status and replayable evidence, and Phase 2 receives a stable `findings.json` contract.

## Final implementation blueprint

**Decisions already made (do not revisit):** Python 3.12 single environment; Playwright async, Chromium only; Pydantic schemas from section 7; element-id-based actions, never LLM selectors or URLs; Network Guard mandatory; findings from the LLM are candidates until verified; deterministic detectors decide severity by rule table; Jinja autoescape always on; axe-core vendored; model IDs only in config; no generated-code execution anywhere.

**Repository layout**

```text
bughunter/
  pyproject.toml  requirements.lock  tasks.ps1  scope.example.toml  bughunter.example.toml
  third_party/axe.min.js  third_party/AXE_LICENSE  third_party/manifest.json
  src/bughunter/
    cli.py  config.py  models.py  scope.py
    browser/  manager.py  guard.py
    crawl/    crawler.py  urls.py
    observe/  dom.py  a11y.py
    detect/   console.py  network.py  images.py  forms.py  axe.py
    agent/    loop.py  policy.py  executor.py  prompts.py
    llm/      client.py  fallback.py  providers/openai_compat.py  providers/gemini.py  fake.py
    verify/   replayer.py
    score/    dedup.py  severity.py
    redact/   redactor.py
    store/    db.py  evidence.py
    report/   json_report.py  html_report.py  templates/report.html.j2
  tests/  unit/  integration/  e2e/  safety/  fixtures/app/
  reference/  (read-only copies of the three upstream repos)
```

**Where to port from (paths inside your local copies)**

| New file | Read this upstream file first |
| --- | --- |
| `models.py` | repo 3 `src/models.py` |
| `crawl/crawler.py`, `observe/dom.py` | repo 3 `src/agent/crawler.py` (the `_DOM_EXTRACT_JS` block and BFS loop); repo 2 `src/agents/exploratory.ts` observe section for the compact element list |
| `observe/a11y.py`, `detect/axe.py` | repo 3 `src/analysis/accessibility.py` |
| `detect/console.py`, `detect/network.py`, `detect/images.py`, `detect/forms.py` | repo 2 `src/tools/console-errors.ts`, `network-errors.ts`, `broken-images.ts`, `validation-errors.ts` |
| `agent/loop.py`, `agent/prompts.py` | repo 2 `src/agents/exploratory.ts` (loop, repeat and stagnation warnings, LLM timeout and 429 backoff); remove the login and checkout instructions |
| `score/dedup.py` | repo 2 `recordUniqueFinding` in `exploratory.ts` |
| `store/db.py` | repo 2 `src/database/database.ts`, `src/repositories/session.repository.ts` |
| `report/*` | repo 3 `src/reporting/*` and `templates/report.html.j2` |
| `llm/prompts` for the interpreter | repo 1 `agent/planner.py` `analyze_failure`, and repo 3 `.claude/skills/ui-tester/prompts/analyze_results.md` |
| `tests/fixtures/app/` | repo 3 `demo/sample_app/`, repo 2 `tests/test-resources/test-app/` |
| Navigation retry idea | repo 1 `browser/playwright_runner.py` retry loop |

**Build order:** M0, then M1 (tests first for `ScopePolicy` and the guard), M2, M3, M4, M5, M6, M7. After each milestone, run the full unit and browser suites and commit with the acceptance criteria listed in section 13. Do not start M5 before M1's safety tests and M4's fake provider exist.

**First commands (PowerShell)**

```powershell
py -3.12 -m venv .venv
./.venv/Scripts/Activate.ps1
$env:PYTHONUTF8 = '1'
pip install -e .[dev]
playwright install chromium
python -m pytest tests/unit -q
```

**Items only you can resolve:** whether each upstream author grants permission to reuse code; which model IDs and free endpoints you will use (check each provider's current documentation); which sites you are actually authorized to test; and whether your examiners expect a UI, in which case add a thin API after M6 rather than before.
