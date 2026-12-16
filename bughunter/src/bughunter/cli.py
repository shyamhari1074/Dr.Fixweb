"""Typer CLI entrypoint for BugHunter."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Optional

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

load_dotenv()

# Local imports
from bughunter.models import CrawlSession, ScopeConfig
from bughunter.scope import ScopePolicy, validate_scope_file
from bughunter.browser.manager import BrowserManager
from bughunter.crawl.crawler import Crawler
from bughunter.observe.dom import observe
from bughunter.observe.a11y import run_axe as find_a11y_issues
from bughunter.detect.console import ConsoleMonitor
from bughunter.detect.network import NetworkMonitor
from bughunter.detect.images import find_broken_images
from bughunter.detect.forms import find_validation_errors
from bughunter.store.db import SessionStore, EvidenceStore
from bughunter.reporting import JSONReporter, HTMLReporter
from bughunter.llm.client import LLMClient, FakeProvider, LLMConfig, LLMProviderConfig
from bughunter.agent.loop import ExplorationAgent

app = typer.Typer(
    name="bughunter",
    help="🕷️ BugHunter — Autonomous website bug-discovery agent (Phase 1)",
    rich_markup_mode="rich",
)
console = Console()


def _setup_logging(level: str) -> None:
    numeric = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s %(levelname)-8s %(name)s — %(message)s",
        datefmt="%H:%M:%S",
    )


def _make_session_id() -> str:
    return f"session_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}"


def _get_sessions_dir() -> Path:
    return Path(os.getenv("BUGHUNTER_SESSIONS_DIR", "sessions"))


def _load_llm_config() -> LLMConfig:
    """Load LLM configuration from environment."""
    # Default to fake provider for testing without API keys
    use_fake = os.getenv("BUGHUNTER_USE_FAKE_LLM", "true").lower() == "true"

    if use_fake:
        return LLMConfig(
            planner=LLMProviderConfig(
                provider="openai_compat",
                base_url="http://localhost:11434/v1",
                model="fake",
                api_key_env="",
            )
        )

    # Real provider config from env
    provider = os.getenv("BUGHUNTER_LLM_PROVIDER", "openai_compat")
    base_url = os.getenv("BUGHUNTER_LLM_BASE_URL", "https://api.openai.com/v1")
    model = os.getenv("BUGHUNTER_LLM_MODEL", "gpt-4o-mini")
    api_key_env = os.getenv("BUGHUNTER_LLM_API_KEY_ENV", "OPENAI_API_KEY")

    return LLMConfig(
        planner=LLMProviderConfig(
            provider=provider,
            base_url=base_url,
            model=model,
            api_key_env=api_key_env,
        )
    )


async def _run_scan(
    scope_file: Path,
    headless: bool = True,
    max_pages: Optional[int] = None,
    max_depth: Optional[int] = None,
    log_level: str = "INFO",
) -> int:
    """Run a complete bug discovery scan."""

    _setup_logging(log_level)

    # 1. Validate and load scope
    console.print(Panel(f"[bold]🕷️ BugHunter Phase 1[/bold]\n[dim]Scope file:[/dim] {scope_file}", border_style="cyan"))

    valid, msg = validate_scope_file(scope_file)
    if not valid:
        console.print(f"[red]✗ Invalid scope file: {msg}[/red]")
        return 1

    scope_policy = ScopePolicy.from_file(scope_file)
    scope_config = scope_policy.config

    # Override limits if provided
    if max_pages:
        scope_config.max_pages = max_pages
    if max_depth:
        scope_config.max_depth = max_depth

    console.print(f"[green]✓ Scope validated[/green]")
    console.print(f"  Target: {scope_config.target_url}")
    console.print(f"  Allowed origins: {scope_config.allowed_origins}")
    console.print(f"  Environment: {scope_config.environment}")
    console.print(f"  Max pages: {scope_config.max_pages}, Max depth: {scope_config.max_depth}")

    # 2. Create session
    session_id = _make_session_id()
    sessions_dir = _get_sessions_dir() / session_id
    sessions_dir.mkdir(parents=True, exist_ok=True)

    session = CrawlSession(
        session_id=session_id,
        started_at=datetime.now(UTC),
        finished_at=None,
        status="running",
        stop_reason=None,
        scope=scope_config,
        tool_versions={
            "bughunter": "0.1.0",
            "playwright": "1.62.0",
        },
        llm_roles={},
        llm_mode="deterministic_only",  # Will update if LLM works
        counters={},
    )

    store = SessionStore(sessions_dir)
    evidence_store = EvidenceStore(sessions_dir)
    store.create_session(session)

    console.print(f"[green]✓ Session created:[/green] {session_id}")

    # 3. Initialize LLM client
    llm_config = _load_llm_config()
    if os.getenv("BUGHUNTER_USE_FAKE_LLM", "true").lower() == "true":
        llm_client = LLMClient(llm_config)
        # Replace with fake provider for testing
        llm_client._providers = [FakeProvider()]
        console.print("[yellow]⚠ Using fake LLM provider (deterministic mode)[/yellow]")
    else:
        llm_client = LLMClient(llm_config)

    # 4. Run browser session
    storage_state = Path(scope_config.storage_state_path) if scope_config.storage_state_path else None

    async with BrowserManager(scope_config, storage_state) as browser_manager:
        context = browser_manager.main_context

        # Create single crawl page and attach monitors once
        crawl_page = await context.new_page()
        console_monitor = ConsoleMonitor(crawl_page)
        network_monitor = NetworkMonitor(crawl_page)

        # 5. Crawl phase
        crawler = Crawler(scope_config=scope_config, context=context, scope_policy=scope_policy)

        console.print("\n[bold]Phase 1: Crawling[/bold]")
        page_records: list = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            crawl_task = progress.add_task("Crawling...", total=None)

            async for page_record in crawler.run():
                page_record.session_id = session_id
                store.save_page(page_record)
                page_records.append(page_record)

                progress.update(crawl_task, description=f"Crawled {len(page_records)} pages")

                # Run deterministic detectors on each page
                await _run_detectors_on_page(
                    crawl_page,
                    page_record,
                    store,
                    evidence_store,
                    console_monitor,
                    network_monitor,
                )

            progress.update(crawl_task, description=f"[green]Crawl complete: {len(page_records)} pages[/green]")

        # 6. Exploration phase (if LLM available)
        if llm_client._providers and not isinstance(llm_client._providers[0], FakeProvider):
            console.print("\n[bold]Phase 2: AI Exploration[/bold]")
            # TODO: Implement exploration agent integration
            console.print("[yellow]Exploration phase not yet implemented[/yellow]")
        else:
            console.print("\n[bold]Phase 2: AI Exploration[/bold]")
            console.print("[dim]Skipped (no LLM configured)[/dim]")

        # 7. Finalize
        session.finished_at = datetime.now(UTC)
        session.status = "completed"

        # Get findings count
        all_findings = store.get_findings(session_id)
        session.counters = {
            "pages_crawled": len(page_records),
            "pages_failed": crawler.stats.pages_failed,
            "findings_total": len(all_findings),
            "findings_by_severity": {
                s: sum(1 for f in all_findings if f.severity == s)
                for s in ["critical", "high", "medium", "low", "info"]
            },
            "blocked_requests": sum(browser_manager.guard.get_counters().values()),
        }
        store.update_session(session)

        # 8. Generate reports
        console.print("\n[bold]Phase 3: Reporting[/bold]")
        json_reporter = JSONReporter(store, evidence_store)
        html_reporter = HTMLReporter(store, evidence_store)

        json_path = sessions_dir / "report.json"
        html_path = sessions_dir / "report.html"

        try:
            json_reporter.generate(session_id, json_path)
            console.print(f"[green]✓ JSON report:[/green] {json_path}")
        except Exception as e:
            console.print(f"[red]✗ JSON report failed:[/red] {e}")

        try:
            html_reporter.generate(session_id, html_path)
            console.print(f"[green]✓ HTML report:[/green] {html_path}")
        except Exception as e:
            console.print(f"[red]✗ HTML report failed:[/red] {e}")

        console.print(f"\n[green]✓ Scan complete[/green]")
        console.print(f"  Session: {session_id}")
        console.print(f"  Pages crawled: {len(page_records)}")
        console.print(f"  Findings: {len(all_findings)}")
        console.print(f"  Data saved to: {sessions_dir}")

    return 0


async def _run_detectors_on_page(
    page: Any,
    page_record: Any,
    store: SessionStore,
    evidence_store: EvidenceStore,
    console_monitor: ConsoleMonitor,
    network_monitor: NetworkMonitor,
) -> None:
    """Run all deterministic detectors on a page."""
    # Navigate to the page
    await page.goto(page_record.final_url, wait_until="domcontentloaded", timeout=15000)
    await page.wait_for_load_state("networkidle", timeout=5000)

    # Run detectors (some are sync, some async)
    all_findings = []

    # Console and network are sync
    for detector_name, detector_fn in [
        ("console", console_monitor.get_findings),
        ("network", network_monitor.get_findings),
    ]:
        try:
            findings = detector_fn()
            for finding in findings:
                finding.session_id = page_record.session_id
                finding.first_seen = datetime.now(UTC)
                finding.last_seen = datetime.now(UTC)
                store.save_finding(finding)
                all_findings.append(finding)
        except Exception as e:
            logging.getLogger(__name__).warning("Detector %s failed: %s", detector_name, e)

    # Async detectors
    async_detectors = [
        ("image", find_broken_images(page)),
        ("form", find_validation_errors(page)),
        ("a11y", find_a11y_issues(page)),
    ]
    for detector_name, coro in async_detectors:
        try:
            findings = await coro
            for finding in findings:
                finding.session_id = page_record.session_id
                finding.first_seen = datetime.now(UTC)
                finding.last_seen = datetime.now(UTC)
                store.save_finding(finding)
                all_findings.append(finding)
        except Exception as e:
            logging.getLogger(__name__).warning("Detector %s failed: %s", detector_name, e)

    # Save screenshot as evidence
    if all_findings:
        evidence = await evidence_store.save_screenshot(page, f"page_{page_record.page_id}")
        for finding in all_findings:
            finding.evidence_ids.append(evidence.evidence_id)
            store.save_finding(finding)


@app.command()
def run(
    scope_file: str = typer.Argument(..., help="Path to scope.toml file"),
    headless: bool = typer.Option(True, "--headless", help="Run browser headless"),
    headed: bool = typer.Option(False, "--headed", help="Run browser headed (visible)"),
    max_pages: int = typer.Option(0, "--max-pages", help="Override max pages (0 = use scope config)"),
    max_depth: int = typer.Option(0, "--max-depth", help="Override max depth (0 = use scope config)"),
    log_level: str = typer.Option("INFO", "--log-level", help="Logging level"),
) -> None:
    """
    Run a bug discovery scan against an authorized website.

    Example:
        bughunter run scope.toml --max-pages 20
    """
    scope_path = Path(scope_file)
    if not scope_path.exists():
        console.print(f"[red]Scope file not found: {scope_file}[/red]")
        raise typer.Exit(1)

    headless = headless and not headed
    max_pages_val = max_pages if max_pages > 0 else None
    max_depth_val = max_depth if max_depth > 0 else None
    exit_code = asyncio.run(_run_scan(scope_path, headless, max_pages_val, max_depth_val, log_level))
    raise typer.Exit(exit_code)


@app.command()
def validate_scope(scope_file: Path = typer.Argument(..., help="Path to scope.toml file")) -> None:
    """Validate a scope file without running a scan."""
    valid, msg = validate_scope_file(scope_file)
    if valid:
        console.print("[green]✓ Scope file is valid[/green]")
    else:
        console.print(f"[red]✗ Invalid scope file: {msg}[/red]")
        raise typer.Exit(1)


@app.command()
def list_sessions() -> None:
    """List all saved sessions."""
    sessions_dir = _get_sessions_dir()
    if not sessions_dir.exists():
        console.print("[yellow]No sessions directory found[/yellow]")
        return

    table = Table(title="BugHunter Sessions")
    table.add_column("Session ID", style="cyan")
    table.add_column("Started", style="dim")
    table.add_column("Status", style="green")
    table.add_column("Target URL", style="blue")

    for session_dir in sorted(sessions_dir.iterdir(), key=lambda d: d.stat().st_mtime, reverse=True):
        if not session_dir.is_dir():
            continue
        db_path = session_dir / "session.sqlite"
        if db_path.exists():
            try:
                import sqlite3
                conn = sqlite3.connect(db_path)
                cursor = conn.execute("SELECT session_id, started_at, status, scope_json FROM sessions LIMIT 1")
                row = cursor.fetchone()
                conn.close()
                if row:
                    import json
                    scope = json.loads(row[3])
                    table.add_row(row[0], row[1][:19], row[2], scope.get("target_url", "unknown"))
            except Exception:
                table.add_row(session_dir.name, "unknown", "error", "error")

    console.print(table)


if __name__ == "__main__":
    app()