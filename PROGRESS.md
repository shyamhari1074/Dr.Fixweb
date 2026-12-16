# BugHunter Phase 2 — Progress Log

**Last Updated:** 2026-12-11  
**Phase:** M0 complete, starting M1/M2 fixes

---

## ✅ Environment Ready (M0 Done)

| Item | Status |
|------|--------|
| Python 3.12.10 | Installed via winget |
| Virtual env | `.venv` at project root |
| Dependencies | playwright 1.62.0, pydantic 2.14, typer, rich, pytest, etc. |
| Click version | Downgraded to 8.1.8 (Typer compat) |
| Chromium | Installed via `playwright install chromium` |
| Unit tests | **46 passing** (scope, crawler, NetworkGuard, redirect, exclude patterns) |

**Commands to resume tomorrow:**
```bash
cd "C:\Users\SHYAM HARI\Desktop\Project main"
source .venv/Scripts/activate
export PYTHONUTF8=1
```

---

## ✅ Live Demo Run Works

```bash
cd bughunter
bughunter validate-scope scope.toml  # ✓
bughunter run scope.toml --max-pages 3  # ✓ 3 pages, 9 findings, 10s
bughunter list-sessions  # ✓
```

**Findings detected on demo site:**
| Detector | Count | Example |
|----------|-------|---------|
| a11y (axe-core) | 3 | landmark-one-main, region |
| console | 3 | 2 warnings (broken_page.html), 1 error (js_error.html) |
| network | 1 | HTTP 404 on broken_image.html |
| image | 1 | Zero-dimension image |

**Session data:** `bughunter/sessions/session_20261211_160548/session.sqlite`

---

## 🐛 Known Bugs (Must Fix Before M2 Done) — **ALL FIXED ✅**

| # | Bug | File:Line | Fix Applied |
|---|-----|-----------|-------------|
| 1 | `hash()` for finding_id → non-reproducible | `detect/images.py`, `detect/forms.py`, `detect/console.py`, `detect/network.py`, `observe/a11y.py` | Added `utils/ids.py` with deterministic SHA256 |
| 2 | Monitors reassigned mid-crawl → events lost | `cli.py:171-178` | Single crawl_page, attach monitors once |
| 3 | Crawler opens redundant page for links | `crawl/crawler.py:270` | Extract links in `_crawl_page` before close |
| 4 | axe-core not vendored (CDN path) | `observe/a11y.py:17` | Already vendored at `third_party/axe.min.js` |
| 5 | EvidenceStore.save_screenshot sync broken | `store/db.py:419-440` | Removed broken sync, use async `save_screenshot` |
| 6 | Form validation not tested | `poor_form.html` not crawled | Reordered index.html links (form first) |

---

## 📋 Milestone Status

| Milestone | Target | Status |
|-----------|--------|--------|
| **M0** Workspace & Licensing | Python 3.12, venv, deps, tests | ✅ **DONE** |
| **M1** Skeleton & Safety Core | ScopePolicy, NetworkGuard, BrowserManager | ✅ **DONE** — 46 unit tests pass |
| **M2** Crawl & Detectors | 5 detectors, crawl limits | ✅ **DONE** — all 6 bugs fixed |
| **M3** Evidence, Dedup, Scoring, Report | JSON + HTML report | ✅ **DONE** — 51 unit tests pass |
| **M4** LLM Abstraction | Provider chain, fallback, fake | 🟡 **Partial** — Gemini configured via OpenAI-compat, .env added, FakeProvider exists |
| **M5** Exploration Agent | OTA loop, policy, executor | ❌ Not started (code exists, not wired) |
| **M6** Verification Engine | Replay, labels, traces | ❌ Not started |
| **M7** Hardening & Demo | Multi-site, precision triage | ❌ Not started |

---

## 📁 Key Files to Know

| File | Purpose |
|------|---------|
| `bughunter/src/bughunter/cli.py` | Main entry, `_run_scan` orchestrates everything |
| `bughunter/src/bughunter/scope.py` | ScopePolicy — single authority on allow/deny |
| `bughunter/src/bughunter/browser/guard.py` | NetworkGuard — intercepts every request |
| `bughunter/src/bughunter/crawl/crawler.py` | BFS crawler with limits |
| `bughunter/src/bughunter/detect/*.py` | 5 deterministic detectors |
| `bughunter/src/bughunter/agent/loop.py` | Exploration agent (not wired) |
| `bughunter/src/bughunter/store/db.py` | SQLite session + evidence store |
| `bughunter/scope.toml` | Demo scope config |
| `demo/buggy_site/` | Test fixture with seeded bugs |

---

## 🎯 Next Session Plan

1. **M4:** LLM Provider abstraction with fallback chain (OpenAI-compatible + Gemini) and FakeProvider
2. **M5:** Wire Exploration Agent with fake provider for OTA loop
3. **M6:** Verification Engine — replay findings in fresh context

---

## 💡 Context for Tomorrow

- **Old code is in `bughunter/`** — we're fixing/extending it, not rewriting from scratch yet
- **Reference repos in `reference/`** — read-only, for porting ideas
- **Blueprint docs:** `AUDIT.md` (findings), `PHASE2_PLAN.md` (14-week plan)
- **Team:** 4 members, one semester
- **No LLM API keys configured** — using `FakeProvider` (deterministic mode)
- **Windows paths:** Session IDs use timestamps, evidence in `sessions/<id>/evidence/`
- **M1 Safety Tests Complete:** 46 unit tests cover redirect chains, exclude patterns, cross-origin subresources, NetworkGuard route interception, production/staging mutation rules
- **M2 Bugs Fixed:** 6/6 (deterministic IDs, monitor attachment, crawler redundancy, axe-core vendor, evidence store, form crawl)
- **M3 Reporting Complete:** JSON + HTML reporters with deduplication by fingerprint, severity scoring, summary stats

---

**Run this to verify tomorrow:**
```bash
cd "C:\Users\SHYAM HARI\Desktop\Project main\bughunter"
source ../.venv/Scripts/activate
export PYTHONUTF8=1
python -m pytest tests/unit -v
bughunter validate-scope scope.toml
```