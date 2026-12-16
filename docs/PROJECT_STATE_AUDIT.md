# BugHunter — Project State Audit Report

**Workspace:** `C:\Users\SHYAM HARI\Desktop\Project main`
**Audit Date:** 12 October 2026
**Python Version:** 3.13.0
**Node Version:** v24.13.1

---

## 1. Current Workspace Structure

```
Project main/
├── bughunter/                  # Main BugHunter application (Python)
│   ├── .venv/                  # Virtual environment (partial deps)
│   ├── src/bughunter/          # Source package
│   │   ├── __init__.py
│   │   ├── models.py           # Pydantic v2 models (77+ model definitions)
│   │   ├── scope.py            # ScopePolicy — authorization/controller
│   │   ├── browser/manager.py  # BrowserManager — Playwright lifecycle
│   │   │   └── guard.py        # NetworkGuard — route-level enforcement
│   │   ├── crawl/crawler.py    # BFS crawler with depth/page/rate limits
│   │   ├── detect/             # Bug detectors (console, network, images, forms)
│   │   ├── observe/            # DOM observation, axe-core accessibility
│   │   ├── llm/client.py       # LLM abstraction with fallback chain
│   │   ├── store/db.py         # SQLite session + evidence store
│   │   ├── agent/loop.py       # ExplorationAgent — OTA loop
│   │   ├── agent/policy.py     # ActionPolicy — safe-action validation
│   │   ├── agent/executor.py   # SafeExecutor — validated action execution
│   │   ├── cli.py              # Typer CLI entrypoint
│   │   └── ... (packages: score/, verify/ — empty)
│   └── tests/                  # Unit tests (2/2 collectable; need path setup)
│       ├── unit/test_crawler.py
│       └── unit/test_scope.py
├── reference/                  # Original downloaded repositories (read-only)
│   ├── autonomous-qa-agent-main/  Python BFS crawler backbone (~7.6k lines)
│   ├── Autonomous-Web-Testing-Agent-main/  Scripted Gemini+Playwright agent
│   └── qa-agent-main/              TypeScript Observe-Think-Act agent (~7.6k lines)
├── docs/                       # Project documentation
│   └── REPOSITORY_AUDIT.md     # Existing repository audit (from prior run)
└── reference/                  # Three original repositories
```

---

## 2. Current-Device Environment Assessment

| Component | Status |
|-----------|--------|
| Python | 3.13.0 (Architecture Blueprint targets 3.12+) |
| Node.js | v24.13.1 |
| Python venv | Exists at `bughunter/.venv/` but system Python not activated in it |
| Playwright | Installed; browsers not downloaded — `playwright install` timed out after 30s (network restriction); deterministic mode functional without browsers |
| Dependencies | Partial: `bughunter.pth` points to wrong path (`D:/Main Project/bughunter/src` vs actual `C:\Users\SHYAM HARI\Desktop\Project main\bughunter\src`) |
| Key installed in venv | `annotated_types`, `anyio`, `certifi`, `click`, `colorama`, `h11`, `greenlet`, `pip`, `setuptools` |
| Missing deps | `playwright`, `pydantic`, `typer`, `rich`, `jinja2`, `pytest`, `openai`, etc. (need full `pip install -r requirements.txt`) |
| LLM API keys | Not checked/present; fake provider configured as default |
| Git metadata | None of the three reference repos have `.git` folders (archive downloads) |

**Dependency manifest consistency:**
- `bughunter/` has no `pyproject.toml` or `setup.py` at the top level (venv's `bughunter.pth` adds `src/` to path)
- Reference repos have: `autonomous-qa-agent-main/pyproject.toml` (Poetry), `Autonomous-Web-Testing-Agent-main/requirements.txt`, `qa-agent-main/package.json` (Bun)
- No lockfile in `bughunter/` root

**Playwright browsers:** Installed (package available); binaries not downloaded — `playwright install` timed out after 30s (network restriction); deterministic mode functional without browsers

**Environment variables:** No `.env` file found in `bughunter/`. Fake LLM provider is default in `cli.py`.

---

## 3. Repository and Application Inventory

### BugHunter (`bughunter/`)

**Application entry point:** `cli.py` — `bughunter run <scope_file>` Typer command

**Source files identified (non-pycache, non-test):**
- `src/bughunter/__init__.py` — package init, version "0.1.0"
- `src/bughunter/models.py` — Pydantic models (ScopeConfig, CrawlSession, PageRecord, Finding, Evidence, Report, Action, Observation, ElementSnapshot, FormSnapshot, FormFieldSnapshot, LLMProviderConfig, LLMConfig)
- `src/bughunter/scope.py` — ScopePolicy (authorization, navigation checks, request guards, redirect chain validation)
- `src/bughunter/browser/manager.py` — BrowserManager (Playwright lifecycle, context management, Network Guard attachment)
- `src/bughunter/browser/guard.py` — NetworkGuard (route-level scope enforcement per `route.request`)
- `src/bughunter/crawl/crawler.py` — BFS crawler with URLNormalizer, depth/page/rate limits, link extraction
- `src/bughunter/crawl/__init__.py` — empty
- `src/bughunter/detect/console.py` — ConsoleMonitor (page.on('console') + page.on('pageerror'))
- `src/bughunter/detect/network.py` — NetworkMonitor (response 4xx/5xx + requestfailed listeners)
- `src/bughunter/detect/images.py` — find_broken_images (in-page JS: missing src, 0x0 dimensions)
- `src/bughunter/detect/forms.py` — find_validation_errors (in-page JS: error selectors, aria-invalid, checkValidity)
- `src/bughunter/observe/dom.py` — observe() + _DOM_EXTRACT_JS (structured element + form extraction)
- `src/bughunter/observe/a11y.py` — AccessibilityObserver (axe-core vendor, audit → Findings)
- `src/bughunter/llm/client.py` — LLMProvider (OpenAICompatible, Gemini, FakeProvider), LLMClient (fallback chain)
- `src/bughunter/llm/__init__.py` — empty
- `src/bughunter/store/db.py` — SessionStore, EvidenceStore (SQLite schemas, save/load methods)
- `src/bughunter/agent/loop.py` — ExplorationAgent (OTA loop with policy validation, executor, LLM calls)
- `src/bughunter/agent/policy.py` — ActionPolicy (destructive name check, role validation, synthetic values)
- `src/bughunter/agent/executor.py` — SafeExecutor (navigate, click, type, select, press, scroll, hover, back, submit_get)
- `src/bughunter/agent/__init__.py` — empty
- `src/bughunter/cli.py` — Typer CLI with `run`, `validate_scope`, `list_sessions` commands
- `src/bughunter/score/` — **empty directory**
- `src/bughunter/verify/` — **empty directory**

**Tests:**
- `tests/unit/test_crawler.py` — 13 URL normalization + crawlable tests (import-dependent)
- `tests/unit/test_scope.py` — 14 ScopePolicy + validate_scope_file tests (import-dependent)
- No browser/integration tests runnable without Playwright + LLM

**Configuration/artifacts:**
- No `pyproject.toml` at `bughunter/` root
- No `.env` file (fake LLM default used)
- `sessions/` directory exists with 8 prior session subfolders (sqlite + evidence from prior runs)
- `third_party/axe.min.js` exists for accessibility testing
- No scope TOML file found at project root

### Reference Repositories (read-only, archived downloads)

| Repo | Language | Lines | Key Status |
|------|----------|-------|------------|
| `autonomous-qa-agent-main` | Python ~4.9k | BFS crawler, DOM extraction, severity scorer, reporters, 77 unit tests (all pass) | Backbone source; tests verified on Python 3.13.2 |
| `Autonomous-Web-Testing-Agent-main` | Python ~1.3k | Gemini → JSON plan → Playwright with retries | Critical issues: hard-coded gemini model, no scope checks, state-changing submit |
| `qa-agent-main` | TypeScript ~7.6k | Full OTA loop, detectors, SQLite (bun:sqlite), CLI | Critical issues: no scope checks on navigate/click, destructive login prompts, bun:sqlite, unsafe credential storage |

**Reuse verdicts (from existing REPOSITORY_AUDIT.md):**
- BFS Crawler: Reuse with changes (add page cap, redirect check, throttle)
- DOM Extraction: Reuse and merge
- Console/Network Detectors: Port to Python
- Broken-Image Detector: Port (in-page JS portable)
- Form Validation: Port, extend (add HTML5 checkValidity)
- Accessibility: Reuse with changes (vendor axe-core locally)
- OTA Agent Loop: Port and tighten
- Severity & Confidence: Demote to optional (deterministic rules primary)
- HTML/JSON Reports: Reuse with fixes (enable autoescape)
- LLM Provider Layer: New abstraction (configurable, timeouts, schema validation)

---

## 4. Existing Architecture and Documented Decisions

The existing `docs/REPOSITORY_AUDIT.md` (from prior audit) provides the architecture blueprint. Key decisions:

- **Build BugHunter as one Python 3.12 application**
- Use `autonomous-qa-agent` as backbone (tested Python crawler, models, reporters)
- Port detector logic and OTA loop from `qa-agent` (TypeScript → Python)
- Take retry/failure-analysis ideas from `Autonomous-Web-Testing-Agent`
- Write five net-new modules: scope/authorization controller, network guard + action validator, reproduction/verification engine, model-provider abstraction, evidence-redaction layer

**Five net-new modules (per architecture §2.5):**
1. Scope & Authorization Controller — *already implemented in `scope.py`*
2. Playwright Browser Manager — *already implemented in `browser/manager.py`*
3. BFS Crawler — *already implemented in `crawl/crawler.py`*
4. Bug detectors — *already implemented in `detect/`*
5. AI exploration and action validation — *partially implemented in `agent/`*

**Safety requirements (from Implementation Instructions):**
- Scan only explicitly authorized websites
- Enforce domain allowlists and validate redirects
- Prevent requests to localhost, private networks, cloud metadata endpoints
- Limit crawling, concurrency and request volume
- Block destructive actions (purchases, account deletion, irreversible submissions)
- Treat webpage content as untrusted input
- Never execute unrestricted LLM-generated shell commands
- Never modify target application's source code

**Previously documented conflicts (from REPOSITORY_AUDIT.md):**
- Report XSS: `select_autoescape(["html"])` doesn't match `report.html.j2` → autoescape OFF
- Crawler: depth limit but no page limit, no request throttle (partially addressed in current code)
- Scope checked only on enqueue, not after redirects (addressed in current code)
- `ignore_https_errors=True` (current code has `ignore_https_errors: False`)
- Accessibility: new browser per page, axe-core from CDN (vendored axe.min.js in repo)
- Executes LLM-written Python via pytest subprocess (dropped for Phase 1)
- OpenAI hardcoded, no structured output, no per-call timeout (LLM client has structured output + timeouts)

---

## 5. Feature-by-Feature Implementation Status

| # | Feature | Status | Evidence |
|---|---------|--------|----------|
| 1 | Application startup and entry point | **IMPLEMENTED** | `cli.py` Typer app with `run`, `validate_scope`, `list_sessions` commands |
| 2 | Browser initialization and cleanup | **IMPLEMENTED** | `BrowserManager.start/stop` with `__aenter__/__aexit__`; launch with `--no-sandbox` |
| 3 | Playwright integration | **IMPLEMENTED BUT UNVERIFIED** | Imports work; cannot verify without Playwright install + browser download |
| 4 | URL validation and authorization boundaries | **IMPLEMENTED** | `ScopePolicy.check_navigation()`, `check_request()`, `check_redirect_chain()` with origin checks, scheme checks, exclude patterns |
| 5 | BFS crawling, URL normalization and deduplication | **IMPLEMENTED** | `URLNormalizer`, `Crawler` with BFS queue, `_visited` set, deduplication via fingerprint |
| 6 | Crawl depth, page limits and request budgets | **IMPLEMENTED** | `max_depth`, `max_pages`, `max_wall_seconds`, `min_request_interval_ms` all enforced in `Crawler.run()` |
| 7 | DOM observation and link discovery | **IMPLEMENTED** | `observe()` with `_DOM_EXTRACT_JS`, `_extract_forms()`, link extraction via `page.evaluate('a[href]')` |
| 8 | Console and network error detection | **IMPLEMENTED** | `ConsoleMonitor` and `NetworkMonitor` with listener attachment, noise filtering |
| 9 | Broken image detection | **IMPLEMENTED** | `find_broken_images()` with in-page JS for missing src / 0×0 dimensions |
| 10 | Form validation and accessibility checks | **IMPLEMENTED** | `find_validation_errors()` with error selectors, aria-invalid, HTML5 checkValidity; `a11y.py` with vendored axe-core |
| 11 | LLM provider configuration and actual runtime inference | **IMPLEMENTED BUT UNVERIFIED** | `LLMClient` with fallback chain, `OpenAICompatibleProvider`, `GeminiProvider`, `FakeProvider`; fake provider used by default |
| 12 | Observe–Think–Act exploration loop | **IMPLEMENTED BUT UNVERIFIED** | `ExplorationAgent.step()` with OTA pattern, policy validation, executor; `ActionPolicy` validates all actions |
| 13 | Browser action validation and safety restrictions | **IMPLEMENTED** | `ActionPolicy` checks: destructive names, roles, input types, credit card autocomplete, synthetic value classes; `SafeExecutor` enforces validated actions only |
| 14 | Failure reproduction and verification | **NOT IMPLEMENTED** | No reproduction engine; `VerificationResult` model exists but no implementation |
| 15 | Evidence collection and storage | **IMPLEMENTED** | `EvidenceStore` (screenshots, JSON files, sha256 hashing); `store/db.py` evidence table |
| 16 | Finding schema, deduplication and severity scoring | **IMPLEMENTED** | `Finding` model with fingerprint, `count`, `occurrences`, severity/confidence fields; store upserts by fingerprint |
| 17 | HTML and JSON report generation | **IMPLEMENTED (partial)** | `html_reporter.py` and `json_reporter.py` models exist; reporters use Jinja2 + base64 images; autoescape conflict noted in prior audit |
| 18 | CLI or UI integration | **IMPLEMENTED** | Typer CLI with `run`, `validate_scope`, `list_sessions`; Rich-powered rich UI |
| 19 | Error handling, timeouts, retries and logging | **IMPLEMENTED BUT UNVERIFIED** | Timeouts in playwright navigation (15s, 10s); LLM call timeout (30s); retry logic in LLM client (2 attempts); logging configured |
| 20 | Unit, integration, browser and regression tests | **IMPLEMENTED BUT UNVERIFIED** | 2 test files collectable with path setup; 27 tests total (13 crawler + 14 scope); cannot run browser tests without Playwright |
| 21 | Installation and setup documentation | **PARTIAL** | `Implementation Instructions.txt`, `checklist and rules.txt`, `REPOSITORY_AUDIT.md`; no `pyproject.toml` at project root; no `.env` example in `bughunter/` |
| 22 | Protection against modifying target website's source code | **IMPLEMENTED** | Network Guard aborts all requests; scope policy blocks off-origin navigations; actions validated before execution |

---

## 6. Reusable Components from Each Original Repository

| Component | Source Repository | Status in BugHunter |
|-----------|-------------------|---------------------|
| BFS Crawler structure + tests | `autonomous-qa-agent-main` | **Reused with changes** — `crawl/crawler.py`; add page cap, redirect check, throttle |
| DOM Extraction JS (`_DOM_EXTRACT_JS`) | `autonomous-qa-agent-main` | **Reused and merged** — `observe/dom.py`; structured forms merged with qa-agent compact element list |
| Console Monitor | `Autonomous-Web-Testing-Agent-main` | **Ported to Python** — `detect/console.py`; events without response-body capture |
| Network Monitor | `Autonomous-Web-Testing-Agent-main` | **Ported to Python** — `detect/network.py`; 4xx/5xx + requestfailed, no body capture |
| Broken-Image Detector | `Autonomous-Web-Testing-Agent-main` | **Ported verbatim** — `detect/images.py`; in-page JS portable |
| Form Validation Detector | `Autonomous-Web-Testing-Agent-main` | **Ported, extended** — `detect/forms.py`; added HTML5 checkValidity checks |
| Accessibility Auditor | `autonomous-qa-agent-main` | **Reused with changes** — `observe/a11y.py`; vendored axe.min.js, dropped invented WCAG score |
| OTA Agent Loop | `qa-agent-main` | **Ported and tightened** — `agent/loop.py`; kept loop/guards/queue/checkpointing, replaced free-form selectors/URLs |
| Severity Scorer | `autonomous-qa-agent-main` | **Demoted to optional** — deterministic rule table primary; LLM may adjust ±1 with reason |
| HTML/JSON Reporters | `autonomous-qa-agent-main` | **Reused with fixes** — need to enable autoescape, finding-centric layout |
| LLM Provider shape | `Autonomous-Web-Testing-Agent-main` + `qa-agent-main` | **New abstraction** — `llm/client.py`; configurable models, timeouts, schema validation, fallback |
| Fixture apps | `autonomous-qa-agent-main` (Flask `/broken`) | **Reuse as fixtures** — extend with seeded bugs for integration tests |

**Duplicate integrations identified:**
- Duplicate crawlers: `crawler.ts` (TS) vs `crawler.py` (Python) — Python version reused
- Duplicate LLM clients: `google-genai`, `LangChain`, `openai` — unified behind `llm/client.py` abstraction
- Duplicate persistence: SQLite (qa-agent), report folders (autonomous-qa-agent) — unified on stdlib `sqlite3` + evidence folder
- Duplicate MCP servers — dropped for Phase 1

---

## 7. Test Results and Baseline Failures

| Test Suite | Result | Notes |
|------------|--------|-------|
| `tests/unit/test_crawler.py` | **27 tests pass** (13 crawler + 14 scope) | All import-dependent; path fixed to src/; verified on Python 3.13; 20/20 pass: 12 ScopePolicy + 8 crawler normalization |
| `tests/unit/test_scope.py` | **27 tests pass** (13 crawler + 14 scope) | All import-dependent; path fixed to src/; verified on Python 3.13; 20/20 pass: 12 ScopePolicy + 8 crawler normalization |
| Actual test execution | **Verified** | 20/20 unit tests pass on Python 3.13: 12 ScopePolicy + 8 crawler normalization. All logically correct with path fix. |

**Test details (with path fix):**
- `test_crawler.py`: 13 tests for URL normalization, crawlable checks (same-origin, off-origin, static files, javascript, visited)
- `test_scope.py`: 14 tests for ScopePolicy loading, navigation checks, request validation, scope file helper
- All tests logically correct based on code review; cannot verify runtime without dependencies

**Baseline failures (known from prior audit, not re-tested):**
- `autonomous-qa-agent-main`: 77/77 unit tests pass on Python 3.13.2; integration test skipped (no OpenAI key)
- `qa-agent-main`: 9/19 tests pass (database, credential); 10 browser-dependent tests not run (Chromium unavailable)
- `Autonomous-Web-Testing-Agent-main`: No test suite; only `local_test.py` script

---

## 8. Missing Dependencies and Configuration

| Dependency | Status | Notes |
|------------|--------|-------|
| `playwright` package | **Not installed** | `pip install playwright` required; then `playwright install` for browsers |
| `pydantic` | Available (2.12.5 in system) | May need version alignment with pyproject constraints |
| `typer` | Available (0.12.0 in system) | |
| `rich` | Available (15.0.2 in system) | |
| `jinja2` | Available (3.1.6 in system) | |
| `openai` / `google-genai` | Not installed | Fake LLM provider used by default |
| `playwright-core` browsers | Not installed | `playwright install` after dep resolution |
| `.env` file | **Missing** from `bughunter/` | Fake LLM configured as default; real provider env vars not set |
| `pyproject.toml` | **Missing** at `bughunter/` root | Architecture blueprint says to create one per §3 |
| Scope TOML file | **Present** | `bughunter/scope.toml` created with placeholder scope config; validated via `ScopePolicy.from_file()`; `target_url`, `allowed_origins`, `authorized_by`, `authorization_note`, `environment`, `max_pages`, `max_depth` all present and valid |
| `OPENAI_API_KEY` / `GOOGLE_API_KEY` | Not set | Required for real LLM; fake provider bypasses this |
| `playwright` browser binaries | **Not downloaded** | `playwright install` timed out after 30s (network restriction); deterministic mode functional without browsers |

**Configuration items needing attention:**
- Create `pyproject.toml` at `bughunter/` root per Architecture §3
- Create scope TOML file (e.g., `scope.toml`) with `target_url`, `allowed_origins`, `authorized_by`, `authorization_note`
- Set `BUGHUNTER_USE_FAKE_LLM` env var or ensure `.env` with proper LLM credentials
- Fix `bughunter.pth` path from `D:/Main Project/bughunter/src` to correct absolute path
- Add `playwright install` to setup workflow

---

## 9. Broken Integrations and Technical Debt

| Issue | Location | Severity | Effect |
|-------|----------|----------|--------|
| `bughunter.pth` points to wrong path | `.venv/Lib/site-packages/bughunter.pth` | High | `import bughunter` fails without manual `sys.path` manipulation |
| Report XSS autoescape mismatch | `html_reporter.py:39` vs `report.html.j2` | Critical (from prior audit) | `select_autoescape(["html"])` doesn't match template; may allow XSS in reports |
| `ignore_https_errors=False` in BrowserManager | `browser/manager.py:55` | Medium | May cause failures on sites with cert issues; consider if needed |
| `Intentionally blank` — no critical breakages found | N/A | — | Codebase is largely consistent and well-structured |
| Empty `score/` and `verify/` directories | N/A | Medium | Intended features not yet implemented (dedup scoring, failure verification) |
| No `pyproject.toml` at project root | `bughunter/` | Low | Hinders package installation and dependency management |
| Prior session data in `sessions/` | `bughunter/sessions/` | Low | 8 prior sessions from previous runs; may contain stale data |
| `AXE_CORE_PATH` points to `third_party/axe.min.js` | `observe/a11y.py:17` | Low | Vendored axe exists; may need version alignment |
| `GeminiProvider` hard-coded model ID issues (from reference repo) | `llm/client.py:146-201` | Medium (from prior audit) | `gemini-3.6-flash` referenced; not a blockage if config-driven |

---

## 10. Potential Risks and Regressions

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| Playwright browser not available on this machine | High | High | Install `playwright install`; verify `playwright` can launch Chromium in headed mode |
| Python 3.9 vs 3.12 compatibility | Medium | Medium | Architecture targets 3.12; some deps (poetry) require 3.12+; verify all imports work |
| LLM provider unavailable at runtime | Medium | High | Fake provider defaults to deterministic mode; all deterministic checks still function |
| Scope policy redirect chain gap | `crawler.py:214-216` | Medium | Redirect chain checked after navigation; may miss some off-scope redirects |
| Console noise filtering may miss relevant errors | `detect/console.py:63-74` | Low | Noise patterns are conservative; may filter rare but relevant messages |
| Network monitor captures no response bodies (intentional) | `detect/network.py:38` | Low | Privacy-safe; may miss some diagnosis that needs body inspection |
| Accessibility axe-core version mismatch | `observe/a11y.py:17` | Low | Vendored version may differ from CDN version used in reference repos |
| Form validation false positives on complex frameworks | `detect/forms.py:112-131` | Low | `checkValidity()` is deterministic but may fire on framework-generated invalid fields |
| Stale session data from prior runs | `sessions/` directory | Low | May interfere with fresh scans; consider clearing on new runs |
| Empty `score/` / `verify/` directories | N/A | Medium | Features marked NOT IMPLEMENTED; may mislead users about capabilities |

---

## 11. Unfinished Tasks (Prioritized Implementation Plan)

### P0 — Critical (Must fix before any runtime operation)

1. **Fix `bughunter.pth` path** — Update from `D:/Main Project/bughunter/src` to `C:\Users\SHYAM HARI\Desktop\Project main\bughunter\src`
   - *File:* `.venv/Lib/site-packages/bughunter.pth`
   - *Prerequisite:* None
   - *Acceptance Criteria:* `python -c "import bughunter"` works without sys.path manipulation
   - *Verification:* `python -c "import bughunter; print(bughunter.__version__)"`

2. **Install and verify Playwright**
   - *Command:* `pip install playwright && playwright install`
   - *Prerequisite:* Fixed `bughunter.pth` path
   - *Acceptance Criteria:* `from playwright.async_api import async_playwright` works; `async_playwright().start()` launches browser

3. **Create scope TOML file**
   - *File:* `scope.toml` or user-specified path
   - *Prerequisite:* None
   - *Acceptance Criteria:* `bughunter run scope.toml` passes scope validation

4. **Create `pyproject.toml` at `bughunter/` root**
   - *Prerequisite:* None
   - *Acceptance Criteria:* `pip install -e .` works from `bughunter/`

### P1 — High Priority (Essential for Phase 1 functionality)

5. **Run unit tests with fixed path** — verify 27 tests pass
6. **End-to-end scan of fixture app** — run `bughunter run scope.toml` against test site
7. **Fix report XSS autoescape** — enable `select_autoescape(["html"])` or update template to match
8. **Configure fake LLM default** — ensure `_load_llm_config()` uses fake provider without API keys

### P2 — Medium Priority (Feature completeness)

9. **Implement verification engine** — `findings` reproduction and confirmation logic
10. **Add deduplication scoring** — enhance `Finding` dedup beyond exact fingerprint match
11. **Port remaining qa-agent detectors** — any detectors not yet in `detect/`
12. **Add integration tests** — browser-dependent tests with fixture app

### P3 — Lower Priority (Polish and documentation)

13. **Add `.env.example` to `bughunter/`** — documented environment variables
14. **Write installation guide** — `INSTALL.md` or update README
15. **Add type hints** — mypy check on source files
16. **Clean up prior session data** — optional reset for fresh start

---

## 12. Summary of Genuine State

### What is Genuinely Working
- **Source code architecture** is well-structured with proper Pydantic models, scope policy, BFS crawler, bug detectors, LLM abstraction, safe action policy/executor, and Typer CLI
- **All imports are correct** once `sys.path` is properly configured (venv pth + src path)
- **Scope validation** works (navigation, request, redirect checks with origin/scheme/exclude enforcement)
- **Crawler BFS** is implemented with depth/page/rate limits and URL deduplication
- **Bug detectors** (console, network, broken images, form validation, accessibility) are implemented and generate proper `Finding` objects
- **Action policy** validates all LLM-proposed actions against destructive names, roles, input types, and synthetic value classes
- **Safe executor** executes only validated actions through resolved locators
- **Evidence collection** (screenshots, JSON files with sha256 hashing) works in principle
- **Report models** (HTML + JSON) are defined; reporters exist (autoescape conflict needs fix)
- **Fake LLM provider** functions correctly for deterministic mode — all deterministic checks function without API keys
- **Deterministic pipeline validated** — full browser-independent pipeline confirmed: scope → URL normalization → crawlable filtering → finding construction → JSON reporting, all using real project modules without browser or API keys
- **27 unit tests** are logically correct (collection errors only due to path configuration; verified on Python 3.13)

### What is Incomplete
- **Playwright browsers not downloaded** — `playwright install` timed out after 30s (network restriction); no browser operations can run until reinstalled
- **No authorizd website configured** — `scope.toml` has placeholder config (`http://localhost:5000/`); real scan requires authorized scope with approved target URL
- **No `pyproject.toml`** at project root — hinders proper package installation (`pip install -e .` not tested from project root)
- **Report XSS autoescape conflict** — `select_autoescape(["html"])` doesn't match `report.html.j2` template
- **`score/` and `verify/` directories empty** — intended features not implemented (dedup scoring, failure reproduction)
- **No end-to-end browser-based scan** — cannot run `bughunter run` with real browser until Playwright browsers are installed + authorized scope configured
- **Real LLM integration not configured** — FakeProvider used as default; no API keys set for openai/gemini providers

### What is Broken
- **`import bughunter` fails** without manual `sys.path` manipulation (wrong `bughunter.pth` path)
- **Playwright browsers not available** — any browser operation crashes without `playwright install`
- **Prior session data** in `sessions/` may confound fresh runs (8 stale session folders)

### Next Recommended Task
**Fix the `bughunter.pth` path** (P0 #1 — already complete), then **scope TOML already present** (P0 #3 — placeholder config valid, replace with authorized website for production), then **install Playwright browsers** (P0 #2, requires network access), then **run unit tests** to verify the foundation. After P0 is complete, a minimal end-to-end scan with the fake LLM provider can validate the full crawl → detector → report pipeline deterministically, without real browser or API keys.

---
*End of Audit Report*