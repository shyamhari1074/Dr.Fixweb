# BugHunter — Repository Audit and Integration Plan

**Date:** 12 October 2026  
**Auditor:** OpenCode + Nemotron  
**Workspace:** `D:\Main Project`

---

## 1. Executive Summary

Three downloaded repositories were inspected. All are **archive downloads without Git metadata** (no `.git` folders). No licenses present in any repository — legal reuse requires author permission or re-implementation.

| Repository | Language | Runtime | Lines (approx.) | Key Characteristic |
|------------|----------|---------|-----------------|-------------------|
| `Autonomous-Web-Testing-Agent-main` | Python | CPython 3.12+ | ~1.3k | Scripted test runner: Gemini → JSON plan → Playwright with retries |
| `qa-agent-main` (package `agentforge`) | TypeScript | Bun 1.4+ | ~7.6k | Full Observe–Think–Act exploration agent with detectors, auth, SQLite persistence |
| `autonomous-qa-agent-main` | Python | CPython 3.12+ | ~4.9k | Backbone: BFS crawler, DOM extraction, OpenAI flow inference, pytest execution, reporters |

**Decision (per Architecture Blueprint):** Build BugHunter as **one Python 3.12 application**. Use `autonomous-qa-agent` as backbone (tested Python crawler, models, reporters). **Port** detector logic and Observe–Think–Act loop from `qa-agent` (TypeScript → Python). Take only retry/failure-analysis ideas from `Autonomous-Web-Testing-Agent`. Write five net-new modules: scope/authorization controller, network guard + action validator, reproduction/verification engine, model-provider abstraction, evidence-redaction layer.

---

## 2. Repository 1: Autonomous-Web-Testing-Agent-main

### 2.1 Structure
```
├── agent/planner.py          # Gemini: requirement → JSON plan + failure analysis
├── browser/playwright_runner.py  # Sync Playwright runner with 3 retries
├── main.py                   # CLI: single/multi test, JSON report
├── mcp_server.py             # Static MCP tools (get_testing_capabilities, create_test_requirement_template)
├── requirements.txt          # google-genai==2.22.0, playwright==1.62.0, mcp==2.2.0, python-dotenv==1.2.3
├── local_test.py             # Demo script
└── reports/, screenshots/    # Committed output files
```

### 2.2 Verified Behavior
- Dependencies install cleanly (`pip install -r requirements.txt` ✓)
- `from mcp.server import MCPServer` imports ✓
- No tests exist — only `local_test.py` script
- No LLM calls executed during audit

### 2.3 Critical Issues
| Issue | Location | Severity |
|-------|----------|----------|
| Hard-coded model ID `gemini-3.6-flash` in two places | `planner.py:101,139` | High |
| `navigate` action has **no scope check** | `playwright_runner.py:37-57` | Critical |
| `submit` uses `form.submit()` — state-changing, bypasses validation | `playwright_runner.py:170-202` | Critical |
| Browser launched **headed** (`headless=False`) | `playwright_runner.py:11` | Medium |
| Screenshot path fixed → overwrites on every failure | `playwright_runner.py:389-391` | Medium |
| MCP server returns static text only | `mcp_server.py` | Low |
| Generated reports/screenshots committed to repo | `reports/`, `screenshots/` | Low |

### 2.4 Reusable Ideas (Not Code)
- **Retry policy:** 3 attempts with 1s backoff (`playwright_runner.py:23-381`)
- **Failure-analysis prompt shape:** requirement + plan + error → `{failure_reason, suggested_action}` (`planner.py:108-143`)
- **Action set:** 9 actions (navigate, click, click_text, type, submit, verify_title, verify_url, verify_text, screenshot)

---

## 3. Repository 2: qa-agent-main (agentforge)

### 3.1 Structure
```
src/
├── agents/
│   ├── exploratory.ts     # 852 lines — core Observe–Think–Act loop
│   └── single-page.ts     # Single-page test planner/executor
├── auth/                  # Login detection, MFA, credential storage (AES-256-CBC)
├── cli/index.ts           # Interactive CLI with session resume
├── database/database.ts   # bun:sqlite wrapper
├── mcp/                   # MCP server + tools
├── repositories/session.repository.ts  # SQLite session persistence
├── services/
│   ├── llm.ts             # LangChain wrapper (Gemini + OpenAI-compat)
│   ├── test-generator.ts  # LLM → Playwright tests
│   └── test-executor.ts   # Runs generated tests
├── tools/
│   ├── broken-images.ts   # In-page JS: missing src, 0×0 natural size
│   ├── console-errors.ts  # console.error/warn + pageerror listeners
│   ├── crawler.ts         # Playwright BFS with auto-scroll
│   ├── layout-audit.ts    # Heuristic layout checks
│   ├── network-errors.ts  # response (4xx/5xx) + requestfailed listeners
│   ├── validation-errors.ts  # CSS heuristics + aria-invalid
│   ├── visual-regression.ts  # pixelmatch via PNGJS
│   └── screenshot.ts
├── types/index.ts         # Global interfaces
└── utils/
    ├── logger.ts, report.ts, helpers.ts
```

### 3.2 Verified Behavior
- `bun install` resolves dependencies ✓
- 19 tests discovered; 9 pass (database, credential tests) ✓
- 10 browser-dependent tests **could not run** — sandbox could not download Chromium
- This says nothing about code quality; tests are well-structured

### 3.3 Core Loop (`exploratory.ts:176-531`)
```
Observe → Think (LLM, 30s timeout, 429 backoff) → Act
  Actions: navigate, click, fill_form, add_to_queue, find_broken_images, record_finding, finish
  Auto-scan after each action: console, network, validation
  Repeat guard (3× same action) + stagnation guard (10 steps no findings)
  Checkpoint to SQLite each step
```

### 3.4 Detectors (Portable In-Page JavaScript)
| Detector | File | Method |
|----------|------|--------|
| Console | `console-errors.ts` | `page.on('console')` + `page.on('pageerror')` |
| Network | `network-errors.ts` | `page.on('response')` (4xx/5xx) + `page.on('requestfailed')` |
| Broken Images | `broken-images.ts` | `img.complete && naturalWidth===0` + missing `src`/`srcset` |
| Validation | `validation-errors.ts` | CSS selectors (`[role=alert]`, `.error`, etc.) + `aria-invalid` |

### 3.5 Critical Issues
| Issue | Location | Severity |
|-------|----------|----------|
| `navigate` calls `page.goto(LLM_URL)` — **no scope check** (scope only in `add_to_queue`) | `exploratory.ts:576-594` | Critical |
| `click`/`fill_form` accept **raw LLM selectors** | `exploratory.ts:596-618` | Critical |
| System prompt: "If you see a Login form, TRY to login" + "Try to add items to cart and proceed to checkout" | `exploratory.ts:347-349` | Critical (opposite of Phase 1 rules) |
| `fill_form` logs **raw typed value** → passwords in logs | `exploratory.ts:614-618` | High |
| `record_finding` findings **never verified** | `exploratory.ts:642-651` | High |
| Auto-scroll loop **no timeout** — hangs on infinite scroll | `crawler.ts:39-55` | Medium |
| Scope compares **hostname only** (ignores scheme/port) | `crawler.ts:83` | Medium |
| Everything tied to **Bun** (`bun:sqlite`) | `database.ts` | High |
| Credentials: AES-256-CBC **no auth tag**, key file on disk | `credential-storage.ts` | High |
| README model names appear stale | `README.md` | Low |

### 3.6 Reusable Components (Port to Python)
- **Observe–Think–Act loop structure** with repeat/stagnation guards and checkpointing
- **Detector logic** (in-page JavaScript nearly verbatim portable)
- **Deduplication** (`recordUniqueFinding` by type + description + selector)
- **SQLite session persistence** concept (use stdlib `sqlite3`)
- **Test generation/execution** concept (deferred for Phase 1)

---

## 4. Repository 3: autonomous-qa-agent-main

### 4.1 Structure
```
src/
├── agent/
│   ├── crawler.py           # BFS crawler with _DOM_EXTRACT_JS
│   ├── executor.py          # pytest subprocess runner
│   ├── flow_inferencer.py   # OpenAI → UserFlow[]
│   └── test_generator.py    # OpenAI → pytest file (ast.parse validation)
├── analysis/
│   ├── accessibility.py     # axe-core via CDN (4.9.1)
│   ├── severity_scorer.py   # Batched OpenAI severity classification
│   └── visual_diff.py       # Pillow pixel diff
├── cli/
│   └── main.py              # Typer + Rich CLI (13-step progress)
├── cli_bridge.py            # Layer 1: Playwright CLI wrapper (subprocess)
├── models.py                # All Pydantic v2 models
├── reporting/
│   ├── html_reporter.py     # Jinja2 + base64 images
│   └── json_reporter.py     # CI-consumable JSON
└── (templates/report.html.j2)
tests/unit/                  # 77 tests — ALL PASS on Windows 3.13.2
demo/sample_app/app.py       # Flask fixture with seeded bugs (/broken)
```

### 4.2 Verified Behavior
- **77 unit tests pass** on Windows (Python 3.13.2, pytest 9.1.1) ✓
- Dependencies from `pyproject.toml` install via Poetry ✓
- Integration test skipped without `OPENAI_API_KEY` (expected)

### 4.3 Critical Issues
| Issue | Location | Severity |
|-------|----------|----------|
| **Report XSS**: `select_autoescape(["html"])` doesn't match `report.html.j2` → autoescape OFF; only 3/54 expressions use `\| e` | `html_reporter.py:39` | Critical |
| Crawler: depth limit but **no page limit, no request throttle** | `crawler.py:256-346` | High |
| Scope checked **only on enqueue**, not after redirects | `crawler.py:319` | High |
| `ignore_https_errors=True` | `crawler.py:295` | Medium |
| Minimal robots.txt parser (no wildcards, no crawl-delay) | `crawler.py:126-154` | Medium |
| Screenshots via CLI bridge **re-navigates each page** (2nd request, loses state) | `cli_bridge.py:290-334` | Medium |
| Accessibility: **new browser per page**, axe-core from **CDN** (fails on CSP/offline) | `accessibility.py:90-124` | High |
| Accessibility: on error returns `[]` → page counted as audited = **false clean pass** | `accessibility.py:118-120` | High |
| Invented **WCAG score formula** (0–100) not standard | `accessibility.py:29-38` | Medium |
| Executes **LLM-written Python via pytest subprocess** | `executor.py:75-189` | Critical (violates safety rules) |
| OpenAI **hardcoded** (`AsyncOpenAI()`), no structured output, no per-call timeout | `flow_inferencer.py:53`, `test_generator.py:97` | High |
| Raw DOM JSON into prompts — **no untrusted-content handling** | `flow_inferencer.py:144-149` | High |
| Makefile requires `make` (Windows lacks) | `Makefile` | Low |

### 4.4 Reusable Components (With Fixes)
- **BFS Crawler** (`crawler.py`) — sound structure + tests; add page cap, URL normalization, post-redirect scope check, throttle; drop CLI-bridge screenshots
- **DOM Extraction JS** (`_DOM_EXTRACT_JS`) — structured forms/inputs; merge with qa-agent compact element list
- **Pydantic Models** (`models.py`) — solid foundation; extend per Architecture §7
- **Reporters** (`html_reporter.py`, `json_reporter.py`) + Jinja template — enable autoescape, add finding-centric layout
- **Visual Diff** (`visual_diff.py`) — defer to Phase 2
- **Severity Scorer** (`severity_scorer.py`) — demote to optional LLM adjustment; deterministic rule table primary
- **CLI Bridge** pattern — keep for artifact capture only

---

## 5. Cross-Cutting Findings

| Category | Finding |
|----------|---------|
| **Licensing** | No LICENSE file in any repo. Default copyright applies. Must obtain written permission from each author or re-implement. |
| **Duplicate Crawlers** | Repo 2 (`crawler.ts`), Repo 3 (`crawler.py`) — unify |
| **Duplicate LLM Clients** | Repo 1 (`google-genai`), Repo 2 (`LangChain`), Repo 3 (`openai`) — unify behind abstraction |
| **Duplicate Persistence** | Repo 2 (SQLite), Repo 3 (report folders), Repo 1 (JSON files) — unify on stdlib `sqlite3` + evidence folder |
| **Duplicate MCP Servers** | Repo 1, Repo 2 — drop for Phase 1 |
| **Incompatible Runtimes** | Bun/TypeScript vs Python — port TypeScript logic to Python |
| **Incompatible Retry/Timeout/JSON Conventions** | Each repo differs — standardize |
| **Three Different Report Formats** | Unify on Architecture §7 schemas |

---

## 6. Component Reuse Matrix (Per Architecture §2.5)

| BugHunter Responsibility | Source | Verdict | Why |
|--------------------------|--------|---------|-----|
| Scope & Authorization Controller | None adequate | **New** | Existing checks partial; miss redirects, ports, LLM navigate path |
| Playwright Browser Manager | Repo 3 crawler launch; Repo 2 monitor attach | **New, thin** | Needs shared context, listeners, tracing, network guard |
| BFS Crawler | Repo 3 `SiteCrawler` | **Reuse with changes** | Sound BFS + tests; add page cap, redirect check, throttle |
| DOM Observation | Repo 3 `_DOM_EXTRACT_JS`; Repo 2 compact snapshot | **Reuse and merge** | Repo 3: structured forms; Repo 2: LLM-friendly visible elements |
| Console/Network Detectors | Repo 2 `ConsoleMonitor`, `NetworkMonitor` | **Port to Python** | Correct events; remove response-body capture (leaks data) |
| Broken-Image Detector | Repo 2 `broken-images.ts` | **Port** | In-page JS portable verbatim |
| Form Validation Detector | Repo 2 `validation-errors.ts` | **Port, extend** | Add HTML5 `checkValidity()` checks (never submit) |
| Accessibility | Repo 3 `AccessibilityAuditor` | **Reuse with changes** | Vendor axe-core locally, run in open page, drop invented score |
| OTA Agent Loop | Repo 2 `exploratory.ts` | **Port and tighten** | Keep loop, guards, queue, checkpointing; replace free-form selectors/URLs |
| Safe Interaction Layer | None | **New** | No repo validates actions |
| Reproduction & Verification | None (Repo 1 retries only) | **New** | Neither `record_finding` nor LLM tests prove a bug |
| Deduplication | Repo 2 `recordUniqueFinding` | **Port and improve** | Exact-match brittle; use normalized fingerprint |
| Severity & Confidence | Repo 3 `SeverityScorer` | **Demote to optional** | Deterministic rule table decides; LLM may adjust ±1 with reason |
| Persistence | Repo 2 SQLite; Repo 3 report layout | **Reuse concepts** | stdlib `sqlite3` + evidence folder |
| HTML/JSON Reports | Repo 3 reporters + template | **Reuse with fixes** | Enable autoescape, finding-centric layout, inline images |
| LLM Provider Layer | Repo 2 `llm.ts` shape; Repo 3 prompts | **New abstraction** | Configurable models, timeouts, schema validation, fallback |
| Generated-pytest Pipeline | Repos 2, 3 | **Drop** | Executes LLM code; not needed for discovery |
| MCP Servers | Repos 1, 2 | **Drop for Phase 1** | Repo 1 static only; no Phase 1 requirement |
| Visual Regression, Layout, Auth | Repos 2, 3 | **Defer** | Out of scope or unsafe by default |
| Fixture Apps | Repo 3 Flask; Repo 2 static | **Reuse as fixtures** | Extend with seeded bugs for integration tests |

---

## 7. Baseline Test Results

### 7.1 autonomous-qa-agent-main (Python)
```
$ python -m pytest tests/unit/ -v
============================= 77 passed, 3 warnings in 3.02s ==============================
```
All unit tests pass on Windows (Python 3.13.2). Integration test skipped (no OpenAI key).

### 7.2 qa-agent-main (TypeScript/Bun)
```
$ bun test
```
- 9 tests pass (database, credential storage)
- 10 browser-dependent tests **not run** (Chromium download unavailable in audit sandbox)
- Tests are well-structured; would likely pass with browser

### 7.3 Autonomous-Web-Testing-Agent-main
- No test suite exists
- Only `local_test.py` script

---

## 8. Integration Plan & Milestones

Following Architecture Blueprint §13:

| Milestone | Deliverable | Key Sources | Acceptance Criteria |
|-----------|-------------|-------------|---------------------|
| **M0** Workspace & Licensing | Python 3.12 env, repos in `reference/`, fixture app runs | All | Repo 3's 77 tests pass; Chromium launches; permission decision made |
| **M1** Skeleton & Safety Core | Config, `ScopePolicy`, `BrowserManager`, `NetworkGuard`, SQLite store, `bughunter run` opens page | New + Repo 3 patterns | Missing scope file refuses; off-origin nav/redirect aborted; `fetch` POST aborted; session row written |
| **M2** Crawl & Deterministic Detectors | Crawler, DOM observation, 5 detectors, `findings.json` | Repo 3 crawler + Repo 2 detectors | Fixture app: every seeded bug found; clean page = 0 findings; limits enforced |
| **M3** Evidence, Dedup, Scoring, HTML Report | Evidence store, fingerprints, severity table, report | Repo 3 reporters + Repo 2 dedup | Duplicates merge with occurrences; report passes escaping test; JSON validates schema |
| **M4** LLM Abstraction | `LLMClient`, providers, fallback, fake provider, deterministic-only mode | Repo 2 `llm.ts` + Repo 3 patterns | Schema violations → 1 repair; timeout/429 paths tested; killing provider → complete deterministic run |
| **M5** Exploration Agent | OTA loop, policy, safe executor, prompt-injection controls, resume | Repo 2 `exploratory.ts` (ported) | All 5 safety fixtures pass; budgets honoured; `resume` continues from checkpoint |
| **M6** Verification Engine | Replay in fresh contexts, labels, traces for confirmed | New | Seeded flaky = `flaky`; deterministic = `confirmed`; unreproducible = `not_reproduced`; guard-induced excluded |
| **M7** Hardening & Demo | Optional thin API, README, runs on 2–3 authorized sites | All | Full run on Windows from clean clone; documented limitations; measured precision reported |

**If time short:** Stop after M6. M1–M3 alone = working deterministic bug finder.

---

## 9. Risks & Mitigations (Per Architecture §14)

| Risk | Impact | Mitigation |
|------|--------|------------|
| No upstream licenses | Cannot legally copy code | Ask authors; or re-implement from design (detectors small/generic) |
| Porting TS → Python detectors | Subtle behavior differences | Port in-page JS verbatim; test on fixture app |
| Free-tier LLM limits/drift | Runs cut short, unstable JSON | Fallback chain, call budget, deterministic mode, configurable models |
| Single-page apps | Content after `domcontentloaded`; false negatives | Wait for network idle with cap; hash-route handling; document limits |
| Network Guard changes app behavior | Blocked POSTs → errors | Tag `guard_induced`, exclude from findings |
| Third-party subresources allowed | Not strictly same-origin | Documented trade-off; config flag to block |
| Heuristic form validation | False positives | Low base confidence; `checkValidity()` deterministic, ranked higher |
| Windows differences | Path, console, event loop surprises | Short paths, `PYTHONUTF8=1`, M0 baseline run |
| Personal data in screenshots | Privacy exposure when shared | `sensitive` flag, masks, report header warning |
| Legal/ethical scope | Testing unauthorized sites | Scope file attestation, production read-only, authorized sites only |

---

## 10. Immediate Next Steps

1. **Create `reference/` folder** and move three repos there (read-only)
2. **Initialize BugHunter package** at `bughunter/` with `pyproject.toml` per Architecture §3
3. **Set up virtual environment** and install dependencies (Playwright 1.62.0, Pydantic 2.10, openai, jinja2, typer, rich, python-dotenv, pytest, ruff, mypy)
4. **Run M0 baseline:** `python -m pytest tests/unit -q` on Repo 3 (already verified: 77 pass)
5. **Start M1:** Implement `ScopePolicy`, `BrowserManager`, `NetworkGuard`, SQLite store
6. **Create fixture app** merging Repo 3 Flask `/broken` + Repo 2 static pages with seeded defects

---

## 11. Files Referenced in This Audit

```
Autonomous-Web-Testing-Agent-main/
  agent/planner.py
  browser/playwright_runner.py
  main.py
  mcp_server.py
  requirements.txt

qa-agent-main/
  src/agents/exploratory.ts
  src/agents/single-page.ts
  src/tools/console-errors.ts
  src/tools/network-errors.ts
  src/tools/broken-images.ts
  src/tools/validation-errors.ts
  src/tools/crawler.ts
  src/auth/*.ts
  src/database/database.ts
  src/repositories/session.repository.ts
  src/services/llm.ts
  package.json
  bun.lock

autonomous-qa-agent-main/
  src/agent/crawler.py
  src/agent/executor.py
  src/agent/flow_inferencer.py
  src/agent/test_generator.py
  src/analysis/accessibility.py
  src/analysis/severity_scorer.py
  src/analysis/visual_diff.py
  src/cli_bridge.py
  src/cli/main.py
  src/models.py
  src/reporting/html_reporter.py
  src/reporting/json_reporter.py
  src/reporting/templates/report.html.j2
  pyproject.toml
  tests/unit/*.py (77 passing)
  demo/sample_app/app.py
```

---

*End of audit. Proceeding to implementation per Architecture Blueprint milestones.*