# BugHunter — Phase 1

Autonomous website bug-discovery agent.

## Quick Start

```powershell
# Setup
.\tasks.ps1 install

# Validate scope file
bughunter validate-scope scope.toml

# Run scan
bughunter run scope.toml --max-pages 20
```

## Installation and Running Instructions

### Prerequisites

- **Windows 10/11** with PowerShell 5.1+
- **Python 3.12** (tested on 3.12.4) — install from [python.org](https://www.python.org/downloads/) or via `winget install Python.Python.3.12`
- **Git** (optional, for cloning)

### Step 1: Create Virtual Environment and Install Dependencies

```powershell
# Navigate to project root
cd D:\Main Project\bughunter

# Run the install task (creates .venv, installs Python deps, installs Playwright Chromium)
.\tasks.ps1 install
```

This runs:
1. `py -3.12 -m venv .venv` — creates virtual environment
2. `pip install -e .[dev]` — installs package in editable mode with dev dependencies
3. `playwright install chromium` — downloads Chromium browser (~190 MB)

**Alternative manual installation:**
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = '1'
pip install --upgrade pip
pip install -e .[dev]
playwright install chromium
```

### Step 2: Configure Scope File

Copy the example scope file and edit it for your authorized target:

```powershell
# Copy example
copy scope.example.toml scope.toml
```

Edit `scope.toml` with your target details:

```toml
target_url = "https://staging.example.edu/"
allowed_origins = ["https://staging.example.edu"]
authorized_by = "Your Name, Role"
authorization_note = "Written approval from site owner dated YYYY-MM-DD"
environment = "staging"  # production | staging | test
allow_mutating_requests = false  # Only honored when environment != 'production'

# Crawl limits
max_depth = 3
max_pages = 50
max_steps = 80
max_wall_seconds = 1800
min_request_interval_ms = 500

# Behavior
respect_robots_txt = true
exclude_path_patterns = [
    "/admin/.*",
    "/api/.*",
    "/logout",
    "/delete.*",
]

# Optional: Path to Playwright storage_state.json for authenticated crawling
# storage_state_path = "./auth/state.json"
```

**Required fields:** `target_url`, `allowed_origins`, `authorized_by`, `authorization_note`

### Step 3: Validate Scope Configuration

```powershell
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = '1'
bughunter validate-scope scope.toml
```

Expected output:
```
✓ Scope file is valid
```

### Step 4: Run a Scan

```powershell
# Basic scan (uses limits from scope.toml)
bughunter run scope.toml

# Override max pages
bughunter run scope.toml --max-pages 20

# Override max depth
bughunter run scope.toml --max-depth 2

# Run in headed (visible) browser mode
bughunter run scope.toml --headed

# Debug logging
bughunter run scope.toml --log-level DEBUG
```

### Step 5: View Results

After completion, results are saved to `sessions/session_<timestamp>/`:

```
sessions/session_20261012_120000/
├── session.sqlite      # All findings, pages, actions
├── evidence/
│   ├── page_p1_*.png   # Screenshots for pages with findings
│   └── ...
```

List all sessions:
```powershell
bughunter list-sessions
```

### Using the Test Fixture App (for development/testing)

A Flask test app with seeded bugs is included at `tests/fixtures/app/`:

```powershell
# Terminal 1: Start the test app (port 5000)
cd tests\fixtures\app
.\.venv\Scripts\Activate.ps1
python app.py

# Terminal 2: Run BugHunter against it
cd D:\Main Project\bughunter
.\.venv\Scripts\Activate.ps1
$env:PYTHONUTF8 = '1'
bughunter run scope_test.toml --max-pages 10
```

The `scope_test.toml` is pre-configured for `http://localhost:5000/`.

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `BUGHUNTER_SESSIONS_DIR` | `sessions` | Base directory for session data |
| `BUGHUNTER_USE_FAKE_LLM` | `true` | Use fake LLM provider (deterministic mode) |
| `BUGHUNTER_LLM_PROVIDER` | `openai_compat` | LLM provider: `openai_compat` or `gemini` |
| `BUGHUNTER_LLM_BASE_URL` | `https://api.openai.com/v1` | OpenAI-compatible base URL |
| `BUGHUNTER_LLM_MODEL` | `gpt-4o-mini` | Model identifier |
| `BUGHUNTER_LLM_API_KEY_ENV` | `OPENAI_API_KEY` | Env var name containing API key |
| `PYTHONUTF8` | `1` | Required for UTF-8 console output on Windows |

To use a real LLM (e.g., OpenAI, OpenRouter, Ollama):
```powershell
$env:BUGHUNTER_USE_FAKE_LLM = "false"
$env:BUGHUNTER_LLM_PROVIDER = "openai_compat"
$env:BUGHUNTER_LLM_BASE_URL = "https://openrouter.ai/api/v1"
$env:BUGHUNTER_LLM_MODEL = "anthropic/claude-3.5-sonnet"
$env:OPENAI_API_KEY = "sk-..."  # or OPENROUTER_API_KEY, etc.
```

### Available Commands

| Command | Description |
|---------|-------------|
| `bughunter run scope.toml` | Run a bug discovery scan |
| `bughunter validate-scope scope.toml` | Validate scope file without scanning |
| `bughunter list-sessions` | List all saved sessions with summaries |
| `.\tasks.ps1 test` | Run unit tests |
| `.\tasks.ps1 lint` | Run ruff linter |
| `.\tasks.ps1 typecheck` | Run mypy type checker |
| `.\tasks.ps1 clean` | Remove .venv, sessions, cache dirs |

### Common Troubleshooting

**1. "playwright not found" or browser launch fails**
```powershell
playwright install chromium
# Or reinstall:
playwright install --force chromium
```

**2. "asyncio.run() cannot be called from a running event loop"**
- Ensure you're not running inside Jupyter/IPython
- Use `python -m bughunter.cli` instead of `bughunter` if entrypoint issues persist

**3. "Scope file not found" or validation errors**
- Ensure `scope.toml` exists in the current working directory
- Check `bughunter validate-scope scope.toml` for specific errors
- Verify `target_url` origin matches an entry in `allowed_origins`

**4. Connection refused / target unreachable**
- Verify the target URL is accessible from your machine
- For local test app: ensure Flask app is running on the correct port
- Check firewall/proxy settings

**5. Unicode/encoding issues on Windows**
- Always set `$env:PYTHONUTF8 = '1'` before running
- Use the provided `tasks.ps1` which sets this automatically

**6. Playwright timeout errors**
- Increase `max_wall_seconds` in scope.toml for slow sites
- Check if target site blocks automated browsers (Cloudflare, etc.)

**7. No findings detected**
- Verify the target site loads correctly in a regular browser
- Check `respect_robots_txt` and `exclude_path_patterns` aren't blocking all pages
- Ensure `environment = "test"` for local development to allow mutations if needed

### Development Workflow

```powershell
# Run tests
.\tasks.ps1 test

# Run with coverage
.\tasks.ps1 test-cov

# Lint
.\tasks.ps1 lint

# Type check
.\tasks.ps1 typecheck

# Clean everything
.\tasks.ps1 clean
```

## Scope File

Copy `scope.example.toml` to `scope.toml` and configure:

```toml
target_url = "https://staging.example.edu/"
allowed_origins = ["https://staging.example.edu"]
authorized_by = "Your Name, Role"
authorization_note = "Written approval from site owner dated YYYY-MM-DD"
environment = "staging"
```

## Safety

- Only scans explicitly authorized targets (scope.toml required)
- Enforces domain allowlists and redirect validation
- Blocks destructive actions (purchases, deletions, etc.)
- Runs in read-only mode on production
- Redacts sensitive data from logs and reports

## Architecture

- **Crawler**: BFS with depth/page/time limits
- **Detectors**: Console, Network, Images, Forms, Accessibility
- **Agent**: Observe–Think–Act loop with LLM (optional)
- **Verification**: Replay in fresh contexts
- **Reports**: JSON + HTML with evidence

## Requirements

- Python 3.12+
- Playwright Chromium