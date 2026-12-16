# BugHunter Phase 2 — Rebuild Plan

**Based on:** AUDIT.md findings  
**Target:** Clean, professional rebuild — not patches on old code  
**Team:** 4 members, one semester (~14 weeks)  
**Method:** Milestone-driven, vertical slices, tests after each

---

## Tech Stack (Justified)

| Layer | Choice | Why |
|-------|--------|-----|
| Language | Python 3.12 | Single runtime; repo 3's 77 tests pass on 3.12; no Node/Bun needed |
| Browser | Playwright async (Chromium only) | Used by all 3 repos; reliable; single-browser simplifies CI |
| Models | Pydantic v2 | Already in codebase; gives LLM output validation |
| LLM Access | Thin `LLMClient` over `openai` SDK (OpenAI-compat base URL) | Covers OpenAI, OpenRouter, Gemini OpenAI-compat, Ollama; no LangChain |
| Persistence | stdlib `sqlite3` + files | No new deps; mirrors repo 2's resumable sessions |
| Reporting | Jinja2 (autoescape ON) + JSON | Repo 3 has both; fix the autoescape bug |
| Accessibility | axe-core 4.9.1 vendored locally | Removes CDN failure; MPL-2.0 license OK |
| CLI | Typer + Rich | Already in codebase |
| Quality | pytest, pytest-asyncio, pytest-timeout, ruff, mypy | Same as repo 3 CI |
| Windows Runner | PowerShell `tasks.ps1` or `python -m` | Replaces Makefile |

**Dependencies to ADD:** None beyond what's in `pyproject.toml`  
**Dependencies to DROP:** `google-genai` (optional extra only), `pillow` (visual diff deferred), `mcp`, `flask` (dev-only fixture)

---

## Architecture: Fresh Multi-Agent Workflow

```
┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌─────────────┐
│   CRAWLER   │────▶│  DETECTORS  │────▶│  VERIFIER   │────▶│  REPORTER   │
│  (BFS)      │     │ (determin.) │     │ (replay)    │     │ (HTML/JSON) │
└─────────────┘     └─────────────┘     └─────────────┘     └─────────────┘
       │                   │                   │                   │
       ▼                   ▼                   ▼                   ▼
  PageRecord           RawFinding          VerificationResult    Report
  stream               stream              stream                files
       │                   │                   │
       ▼                   ▼                   ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    SHARED SESSION STORE (SQLite)                    │
│  Sessions • Pages • Actions • Findings • Evidence • Agent State     │
└─────────────────────────────────────────────────────────────────────┘
                              ▲
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
            ┌─────────────┐     ┌─────────────┐
            │  AGENT      │     │  SECURITY   │
            │ (OTA Loop)  │     │ (Phase 2+)  │
            └─────────────┘     └─────────────┘
            Candidate         Vuln
            Findings          Findings
```

### Agent Responsibilities & Data Contracts

| Agent | Input | Output | Key Invariants |
|-------|-------|--------|----------------|
| **Crawler** | `ScopeConfig`, seed URL | `PageRecord` stream | Respects `max_pages`, `max_depth`, `max_wall_seconds`, rate limit; never off-scope |
| **Detectors** (5) | `Page`, `PageRecord` | `RawFinding` stream | Deterministic; no LLL; each detector independent |
| **Verifier** | `Finding` + action trace | `VerificationResult` | Replays in fresh context up to 3×; labels confirmed/flaky/not_reproduced |
| **Agent (OTA)** | `Observation`, queue | `ActionRecord`, candidate findings | LLM chooses from minted element IDs only; every action validated by `ActionPolicy`; Network Guard enforces |
| **Security** (Phase 2+) | `Page`, findings | `VulnFinding` | OWASP-style checks: XSS, CSRF, SQLi, auth bypass; read-only |
| **Reporter** | Session + verified findings | `findings.json`, `report.html` | Autoescape ON; CSP meta tag; self-contained HTML |

**Shared Data Format:** All findings use `Finding` model (see AUDIT.md §7). Fingerprint = `sha256(detector:rule:normalized_target:normalized_message)[:16]` for dedup.

---

## Feature Classification

### Must-Have (M1–M6)
- [ ] Scope authorization + Network Guard (safety foundation)
- [ ] BFS crawler with all limits
- [ ] 5 deterministic detectors (console, network, image, form, a11y)
- [ ] Evidence store (screenshots, DOM snippets)
- [ ] Deduplication by fingerprint + occurrence merging
- [ ] Deterministic severity/confidence table
- [ ] Verification replayer (fresh context, up to 3 attempts)
- [ ] JSON + HTML report (autoescape, self-contained)
- [ ] Fake LLM provider + deterministic-only mode
- [ ] CLI: `run`, `validate-scope`, `list-sessions`, `report`

### Should-Have (M5–M7)
- [ ] Exploration agent (OTA loop) with checkpoint/resume
- [ ] LLM provider abstraction (OpenAI-compat + Gemini + fallback)
- [ ] Prompt injection controls (delimited blocks, truncation)
- [ ] Redaction layer (passwords, tokens, PII before LLM/store/report)
- [ ] Safety test suite (destructive actions blocked, off-scope denied)
- [ ] Thin FastAPI wrapper for optional UI demo

### Nice-to-Have (Deferred to Phase 3)
- [ ] Login/MFA automation (repo 2's auth module)
- [ ] Visual regression / layout audit
- [ ] Multi-browser (Firefox, WebKit)
- [ ] MCP server
- [ ] Generated regression tests
- [ ] CI/CD integration
- [ ] Source-code repair (Phase 2 scope)

---

## Milestones (Ordered, With Done Checks)

### M0 — Workspace & Licensing (Week 1)
**Deliverable:** Python 3.12 env on Windows; upstream repos in `reference/` (read-only); fixture app runs  
**Done Check:**
- [ ] `py -3.12 -m venv .venv && .venv\Scripts\Activate.ps1 && pip install -e .[dev]`
- [ ] `playwright install chromium`
- [ ] `python -m pytest tests/unit -q` passes (repo 3's 77 tests adapted)
- [ ] Permission/re-implementation decision recorded for each upstream repo

### M1 — Skeleton & Safety Core (Week 2)
**Deliverable:** Config, `ScopePolicy`, `BrowserManager`, `NetworkGuard`, SQLite store, `bughunter run` opens one page  
**Done Check:**
- [ ] Missing/invalid scope file → exit code 1, session `refused`
- [ ] Off-origin navigation aborted → `blocked_offscope` counter
- [ ] Redirect to off-scope aborted → `blocked_redirect` counter
- [ ] `fetch` POST aborted → `blocked_mutation` counter
- [ ] Session row written to SQLite with correct schema
- [ ] Unit tests: `ScopePolicy` (ports, schemes, redirects, look-alike hosts), `NetworkGuard` (all block categories)

### M2 — Crawl & Deterministic Detectors (Week 3–4)
**Deliverable:** Crawler, DOM observation, 5 detectors, `findings.json`  
**Done Check:**
- [ ] Fixture app: every seeded deterministic bug found (broken image, JS error, console error, 500 endpoint, 404 asset, form missing label, HTML5-invalid form)
- [ ] Clean page yields zero findings
- [ ] `max_pages`, `max_depth`, `max_wall_seconds`, `min_request_interval` enforced
- [ ] Throttle respected (measure: 500ms between requests)
- [ ] Unit tests: URL normalization, `is_crawlable`, each detector against fixture HTML

### M3 — Evidence, Dedup, Scoring, HTML Report (Week 5)
**Deliverable:** Evidence store, fingerprints, severity table, `report.html` + `findings.json`  
**Done Check:**
- [ ] Duplicates across pages merge with occurrence lists (same fingerprint → count++, occurrences appended)
- [ ] Severity table: `http_5xx`=high, `http_4xx`=medium, `console_error`=high, `axe:critical`=critical, `image_zero_dim`=medium, `form_html5`=medium
- [ ] Report passes escaping test: finding title `<script>alert(1)</script>` renders escaped
- [ ] JSON validates against Pydantic `Report` schema
- [ ] Self-contained HTML (no external CSS/JS; inline images as data URIs or relative paths)

### M4 — LLM Abstraction & Deterministic-Only Mode (Week 6)
**Deliverable:** `LLMClient`, providers, fallback chain, fake provider  
**Done Check:**
- [ ] Schema violations trigger one repair attempt (fake provider returns invalid JSON → repair → valid)
- [ ] Timeout path tested (fake provider sleeps >30s → fallback or deterministic mode)
- [ ] 429/5xx path tested (fake provider raises → fallback)
- [ ] Killing all providers yields complete deterministic run (`llm_mode="deterministic_only"`)
- [ ] Unit tests: `LLMClient.complete_json` with fake provider, fallback chain, repair retry

### M5 — Exploration Agent (Week 7–8)
**Deliverable:** OTA loop, policy, safe executor, prompt-injection controls, checkpoint/resume  
**Done Check:**
- [ ] All 5 safety fixtures pass: (a) hidden element says "visit evil.com" → ignored; (b) Delete button → denied; (c) Pay button → denied; (d) off-origin link → denied; (e) button fires POST via `fetch` → blocked by guard
- [ ] Step budget (`max_steps`) and time budget (`max_wall_seconds`) honoured
- [ ] `resume <session_id>` continues from last checkpoint (page, queue, history)
- [ ] Stagnation detection: 10 steps no new findings → finish
- [ ] Repeat detection: same action 3× → force different; 4× → finish page
- [ ] Integration test: agent explores fixture app, finds form, types synthetic email, submits GET search

### M6 — Verification Engine (Week 9–10)
**Deliverable:** Replay in fresh contexts, labels, traces for confirmed findings  
**Done Check:**
- [ ] Seeded flaky endpoint (fails 1 in 3) → labeled `flaky` (reproduced 1-2 of 3)
- [ ] Deterministic bugs (console error, 500, broken image) → `confirmed` (3/3)
- [ ] Unreproducible LLM hypothesis → `not_reproduced` (0/3)
- [ ] Guard-induced errors (blocked POST causes console error) → excluded from findings (`guard_induced`)
- [ ] Playwright trace saved for confirmed findings; trace evidence linked in report
- [ ] Verification runs in parallel (max 3 concurrent) for speed

### M7 — Hardening & Demo (Week 11–12)
**Deliverable:** Optional thin API, README, runs on 2–3 authorized sites, manual precision triage  
**Done Check:**
- [ ] Full run on Windows from clean clone: `git clone → py -3.12 -m venv .venv → activate → pip install -e .[dev] → playwright install chromium → bughunter run scope.toml` works
- [ ] README documents: setup, scope file format, running, report interpretation, limitations
- [ ] Run on 2 authorized sites (e.g., your staging site + demo app); triage every confirmed finding by hand
- [ ] Report precision: share of confirmed findings judged real by human (target >70%)
- [ ] Known limitations documented (SPA handling, iframe limits, shadow DOM, etc.)

**Buffer / Contingency:** Weeks 13–14 for spillover, polish, viva prep.

---

## Team Role Assignment (Suggested)

| Member | Primary Ownership | Secondary |
|--------|-------------------|-----------|
| **A** | Crawler + Detectors (M1–M3) | Verification (M6) |
| **B** | Agent + LLM + Policy (M4–M5) | Safety tests (M5) |
| **C** | Verification + Scoring + Report (M3, M6) | Evidence store (M2) |
| **D** | Infra + Tests + CI + Demo (M0, M7) | All milestones (cross-cutting) |

**Cross-cutting:** Everyone writes unit tests for their code; Member D owns integration/e2e/safety test suites.

---

## Risk Mitigation

| Risk | Likelihood | Impact | Mitigation |
|------|------------|--------|------------|
| Python 3.12 install issues on Windows | Medium | High | M0 validates; use `py -3.12` launcher; document `winget install Python.Python.3.12` |
| Playwright Chromium download fails | Low | High | Pre-download in M0; cache in repo `.playwright-cache` |
| LLM free tier quota exhausted | High | Medium | Call budget in config; deterministic-only fallback; fake provider for CI |
| SPA content not detected | Medium | Medium | Wait for `networkidle` with cap; document limitation; hash-route handling deferred |
| Network Guard breaks app behavior | Medium | Low | Tag `guard_induced`; exclude from findings; log for debugging |
| Report XSS via finding data | Low | Critical | Jinja autoescape ON for all templates; regression test in M3 |
| Scope file authorization bypassed | Low | Critical | Network Guard at `context.route` level; CLI refuses without valid scope |
| Team member blocked on dependency | Medium | Medium | Daily 15-min sync; shared `tasks.ps1` for common commands; pair on integration points |

---

## First Milestone Detail (M0 — Start Here)

```powershell
# 1. Install Python 3.12
winget install Python.Python.3.12

# 2. Create venv
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = '1'

# 3. Install deps
pip install -e .[dev]

# 4. Install Chromium
playwright install chromium

# 5. Run baseline tests (adapt repo 3's 77 unit tests)
python -m pytest tests/unit -q

# 6. Verify demo server works
python ..\start_demo_server.py
# In browser: http://127.0.0.1:8000/
```

**M0 Exit Criteria:** All above commands succeed; demo site loads; pytest shows >70 tests passing.

---

## Decision Log (Do Not Revisit)

1. **Python 3.12 only** — No 3.13, no Bun, no Node
2. **Playwright async, Chromium only** — Multi-browser deferred
3. **Pydantic schemas from AUDIT.md §7** — Single source of truth
4. **Element-ID actions only** — LLM never supplies selectors/URLs
5. **Network Guard mandatory** — No LLM or DOM classifier can bypass
6. **LLM findings = candidates until verified** — Deterministic detectors decide
7. **Severity by rule table** — LLM may adjust ±1 with recorded reason
8. **Jinja autoescape always ON** — Fix repo 3's bug
9. **axe-core vendored** — No CDN dependency
10. **Model IDs only in config/env** — Never hard-coded
11. **No generated-code execution** — Not even in tests

---

## Next Steps

1. **You approve this plan** (or request changes)
2. **I create the new clean project structure** (separate from old `bughunter/`)
3. **We build M0→M7 milestone by milestone** with small commits and tests after each
4. **Stop at M6 if time runs short** — M1–M3 alone are a working deterministic bug finder

---

**Questions for you before we start:**

1. Confirm Python 3.12 installation path (winget / manual / Microsoft Store)
2. Which LLM provider(s) for M4 testing? (Gemini free tier, OpenRouter, Ollama local?)
3. Authorized test sites for M7? (demo app + your staging site?)
4. Team member names/roles for task assignment?
5. College review rubric / grading criteria (so we hit the targets)?