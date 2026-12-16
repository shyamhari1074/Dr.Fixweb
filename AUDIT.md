# BugHunter Phase 1 — Audit Findings

**Date:** 2026-12-11  
**Auditor:** Claude Opus 5.5 (ponytail mode)  
**Scope:** Complete read-only review of the existing `bughunter/` source tree, reference repositories, and demo fixtures.

---

## 1. What the Current Code Actually Does

### High-Level Flow
1. **CLI Entry** (`cli.py:run`) — Loads a `scope.toml` file, validates authorization, creates a session
2. **Browser Manager** (`browser/manager.py`) — Launches Playwright Chromium, creates a context with Network Guard attached via `context.route("**/*")`
3. **Scope Policy** (`scope.py`) — Single authority on allowed origins, redirects, mutations, and exclude patterns
4. **Network Guard** (`browser/guard.py`) — Intercepts every request, enforces scope at network level (defense in depth)
5. **BFS Crawler** (`crawl/crawler.py`) — Breadth-first crawl with depth, page count, wall-time, and rate limits
6. **Deterministic Detectors** (run on each crawled page):
   - Console errors/warnings (`detect/console.py`)
   - Network failures 4xx/5xx (`detect/network.py`)
   - Broken images (`detect/images.py`)
   - Form validation errors (`detect/forms.py`)
   - Accessibility via axe-core (`observe/a11y.py`)
7. **Exploration Agent** (`agent/loop.py`) — Observe→Think→Act loop (LLM-driven, **not yet integrated** in the main run)
8. **Storage** (`store/db.py`) — SQLite session store + evidence files
9. **Reporting** — Not yet implemented (only `list_sessions` CLI command exists)

### Key Architecture Decisions (Good)
- **Scope Policy as single authority** — All navigation/request checks funnel through `ScopePolicy`
- **Network Guard at `context.route` level** — LLM cannot bypass; catches mutations, off-scope redirects, POSTs
- **Element IDs minted by BugHunter** — LLM never supplies selectors/URLs, only `e1`, `e2`… from Observation
- **Synthetic values only** — `type` actions use fixed classes (`empty`, `short`, `synthetic_email`, etc.)
- **Destructive action deny-list** — Click blocked on names like "delete", "pay", "confirm", "logout"
- **Fake LLM provider** — Deterministic mode works without API keys
- **Structured Pydantic models** — `Finding`, `PageRecord`, `ActionRecord`, `Evidence` with clear schemas

---

## 2. Why It Doesn't Work As Intended

### A. Wrong Architecture / Workflow Design

| Issue | Location | Impact |
|-------|----------|--------|
| **Exploration agent not wired into main run** | `cli.py:214-220` | Phase 2 (AI exploration) is a stub; only deterministic crawl runs |
| **No verification/reproduction engine** | Missing `verify/replayer.py` | Findings stay at `status="candidate"`; no confirmed/flaky labels |
| **No deduplication** | Missing `score/dedup.py` | Same bug on multiple pages = multiple findings |
| **No severity/confidence scoring** | Missing `score/severity.py` | All findings use detector defaults |
| **No HTML/JSON report output** | Missing `report/` package | End product (report) doesn't exist |
| **Redaction layer missing** | Missing `redact/redactor.py` | Page text/URLs go to LLM/storage raw |

### B. Weak Agent Roles / Prompts

| Issue | Location | Impact |
|-------|----------|--------|
| **System prompt baked into agent** | `agent/loop.py:189-225` | Hard to iterate; no prompt versioning |
| **No interpreter/prioritizer roles** | `llm/client.py` only has planner | No post-verification analysis or final summary |
| **Stagnation logic too simple** | `agent/loop.py:100-117` | Only counts steps without findings; no semantic "stuck" detection |

### C. Bugs and Missing Error Handling

| Bug | Location | Severity |
|-----|----------|----------|
| **Crawler creates new page for link extraction** | `crawl/crawler.py:270` | Each `_enqueue_links` opens/closes a page — slow, flaky |
| **Console/Network monitors attached to wrong page** | `cli.py:171-178` | Monitors created on one page, then reassigned; events lost during crawl |
| **`find_broken_images` uses `hash()` for finding_id** | `detect/images.py:90` | `hash()` is randomized per process — non-reproducible IDs |
| **`find_validation_errors` same `hash()` issue** | `detect/forms.py:167` | Same problem |
| **EvidenceStore.save_screenshot sync version broken** | `store/db.py:419-440` | Returns dummy Evidence without actually saving |
| **ScopePolicy `_exclude_patterns` not used in crawler** | `crawl/crawler.py:289` | Check uses `"offscope" in reason` string match — fragile |
| **LLM fallback chain untested** | `llm/client.py:256-292` | No tests for timeout/429/5xx fallback paths |
| **ActionExecutor `_execute_navigate` uses page attribute** | `agent/executor.py:94` | `page._next_queue_url` is a hack; not passed properly |

### D. Wrong Tool / Library Choices

| Choice | Problem |
|--------|---------|
| **axe-core from CDN (vendored path wrong)** | `observe/a11y.py:17` points to `../../../third_party/axe.min.js` — file doesn't exist |
| **Playwright `ignore_https_errors=False` hardcoded** | `browser/manager.py:55` — should be configurable for test envs |
| **No `pytest-playwright` for browser tests** | Integration tests can't run reliably |
| **Poetry + `pyproject.toml` requires Python 3.12** | Current machine has 3.9.13 / 3.13 — blocks install |

### E. Missing Tests, Logging, Config

| Missing | Where Needed |
|---------|--------------|
| **Unit tests** | `tests/` directory empty — no test coverage at all |
| **Integration tests** | No fixture app wired for automated runs |
| **Safety tests** | No tests for Network Guard blocks, destructive action denials |
| **Structured logging** | `print`/`console.print` mixed with `logging` — no correlation IDs |
| **Config validation** | LLM provider config has no schema validation for `base_url` format |
| **Windows path handling** | Session IDs use timestamps with colons — invalid on Windows |

---

## 3. What Is Worth Keeping

| Component | Reason |
|-----------|--------|
| `models.py` | Clean Pydantic v2 schemas; single source of truth for data contracts |
| `scope.py` / `ScopePolicy` | Correct authorization model; only authority on allow/deny |
| `browser/guard.py` / `NetworkGuard` | Network-level enforcement is the right defense-in-depth layer |
| `crawl/crawler.py` (core BFS logic) | Sound structure with limits; just needs fixes |
| `detect/console.py`, `detect/network.py` | Correct event listeners; portable logic |
| `detect/images.js`, `detect/forms.js` | In-page JS is well-written; port almost verbatim |
| `observe/dom.py` | Structured DOM extraction with minted element IDs |
| `agent/policy.py` | Safe action policy is thorough and correct |
| `agent/executor.py` | Resolves element IDs to locators; no raw selectors |
| `store/db.py` | SQLite schema is complete with proper indexes |
| `llm/client.py` | Provider abstraction with fallback chain and repair retry |
| `cli.py` structure | Typer + Rich is appropriate; command layout is clean |

---

## 4. What Must Be Thrown Away / Rewritten

| Component | Action | Replacement |
|-----------|--------|-------------|
| `cli.py:_run_scan` (detector wiring) | Rewrite | Attach monitors to crawl page once; run detectors after each navigation |
| `crawl/crawler.py:_enqueue_links` | Rewrite | Extract links from the *same* page used for crawling; don't open new page |
| `observe/a11y.py` | Fix + vendored axe-core | Download axe.min.js to `third_party/`, fix path |
| `detect/images.py`, `detect/forms.py` finding_id | Fix | Use deterministic fingerprint (detector+rule+normalized target) |
| `store/db.py:EvidenceStore.save_screenshot` | Fix | Implement properly (async version works) |
| `agent/loop.py` prompt | Extract | Move to `agent/prompts.py` with versioning |
| **Missing modules** | Create new | `verify/replayer.py`, `score/dedup.py`, `score/severity.py`, `redact/redactor.py`, `report/*` |

---

## 5. Clarifying Questions (Need Your Input)

1. **Target websites for Phase 2 demo** — Only the local `demo/buggy_site`, or also a staging site you have written permission for? (Affects scope file examples and test fixtures)

2. **LLM provider for demos** — Will you use a free tier (Gemini, OpenRouter, Ollama local)? Need to know to configure `llm` section in scope/config and test fallback chain.

3. **Report format priority** — Is `report.html` (for viva presentation) more important than `findings.json` (for Phase 2 repair pipeline)? Affects M3 milestone ordering.

4. **Team skill split** — 4 members: who owns (a) crawler/detectors, (b) agent/LLM, (c) verification/reporting, (d) infra/tests? Affects task assignment in plan.

5. **College review criteria** — Is there a rubric (e.g., "must detect X bug types", "must show AI exploration", "must have reproducibility")? Ensures we hit the grading targets.

---

## 6. Summary Verdict

**The prototype has a solid safety foundation** (scope policy, network guard, action policy, synthetic values) but **the detection-to-report pipeline is incomplete**. The exploration agent exists but isn't wired. No verification, dedup, scoring, or reporting.

**Estimated effort to working M3 (deterministic crawl + detectors + report):** ~2-3 weeks for 4-person team.  
**Estimated effort to M6 (full AI + verification):** ~6-8 weeks.

**Recommendation:** Proceed with the Phase 2 plan (M1→M7) but **start with M1-M3 as a deterministic-only vertical slice** — one URL in, real `findings.json` + `report.html` out — before adding LLM exploration. This de-risks the core pipeline and gives you a demoable artifact early.