<#
.SYNOPSIS
    BugHunter task runner for Windows (replaces Makefile)

.DESCRIPTION
    Provides common development tasks: install, test, lint, typecheck, run.

.EXAMPLE
    .\tasks.ps1 install
    .\tasks.ps1 test
    .\tasks.ps1 run --scope scope.toml
#>

param(
    [Parameter(Mandatory=$true, Position=0)]
    [ValidateSet('install', 'install-browsers', 'test', 'test-unit', 'test-cov', 'lint', 'typecheck', 'run', 'clean')]
    [string]$Task,

    [string]$ScopeFile = "scope.toml",
    [switch]$Headed,
    [int]$MaxPages,
    [int]$MaxDepth,
    [string]$LogLevel = "INFO"
)

$ErrorActionPreference = "Stop"

function Invoke-Install {
    Write-Host "Creating virtual environment..." -ForegroundColor Cyan
    py -3.12 -m venv .venv
    . .\.venv\Scripts\Activate.ps1
    $env:PYTHONUTF8 = '1'
    pip install --upgrade pip
    pip install -e .[dev]
    Write-Host "Installing Playwright Chromium..." -ForegroundColor Cyan
    playwright install chromium
    Write-Host "Install complete!" -ForegroundColor Green
}

function Invoke-InstallBrowsers {
    . .\.venv\Scripts\Activate.ps1
    playwright install chromium
}

function Invoke-Test {
    . .\.venv\Scripts\Activate.ps1
    $env:PYTHONUTF8 = '1'
    pytest tests/ -v
}

function Invoke-TestUnit {
    . .\.venv\Scripts\Activate.ps1
    $env:PYTHONUTF8 = '1'
    pytest tests/unit/ -v
}

function Invoke-TestCov {
    . .\.venv\Scripts\Activate.ps1
    $env:PYTHONUTF8 = '1'
    pytest tests/ --cov=src/bughunter --cov-report=html --cov-report=term
}

function Invoke-Lint {
    . .\.venv\Scripts\Activate.ps1
    ruff check src/ tests/
}

function Invoke-TypeCheck {
    . .\.venv\Scripts\Activate.ps1
    mypy src/bughunter
}

function Invoke-Run {
    . .\.venv\Scripts\Activate.ps1
    $env:PYTHONUTF8 = '1'

    $args = @("run", $ScopeFile)
    if ($Headed) { $args += "--headed" }
    if ($MaxPages) { $args += "--max-pages", $MaxPages }
    if ($MaxDepth) { $args += "--max-depth", $MaxDepth }
    $args += "--log-level", $LogLevel

    bughunter @args
}

function Invoke-Clean {
    Write-Host "Cleaning build artifacts..." -ForegroundColor Cyan
    Remove-Item -Recurse -Force .venv -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force .pytest_cache -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force __pycache__ -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force htmlcov -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force .ruff_cache -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force .mypy_cache -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force sessions -ErrorAction SilentlyContinue
    Write-Host "Clean complete!" -ForegroundColor Green
}

switch ($Task) {
    'install' { Invoke-Install }
    'install-browsers' { Invoke-InstallBrowsers }
    'test' { Invoke-Test }
    'test-unit' { Invoke-TestUnit }
    'test-cov' { Invoke-TestCov }
    'lint' { Invoke-Lint }
    'typecheck' { Invoke-TypeCheck }
    'run' { Invoke-Run }
    'clean' { Invoke-Clean }
}