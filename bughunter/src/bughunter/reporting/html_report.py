"""HTML report generator for BugHunter."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bughunter.models import CrawlSession, Finding, PageRecord
from bughunter.store.db import SessionStore, EvidenceStore


class HTMLReporter:
    """Generates HTML report from session data."""

    def __init__(self, session_store: SessionStore, evidence_store: EvidenceStore) -> None:
        self.session_store = session_store
        self.evidence_store = evidence_store

    def generate(self, session_id: str, output_path: Path | None = None) -> str:
        """Generate HTML report for a session."""
        session = self.session_store.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        findings = self.session_store.get_findings(session_id)
        pages = self._get_pages(session_id)

        html = self._render_html(session, findings, pages)

        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(html, encoding="utf-8")

        return html

    def _get_pages(self, session_id: str) -> list[PageRecord]:
        """Load all pages for a session."""
        import sqlite3

        with sqlite3.connect(self.session_store.db_path) as conn:
            cursor = conn.execute(
                "SELECT * FROM pages WHERE session_id=?", (session_id,)
            )
            pages = []
            for row in cursor.fetchall():
                pages.append(
                    PageRecord(
                        page_id=row[0],
                        session_id=row[1],
                        url=row[2],
                        final_url=row[3],
                        depth=row[4],
                        discovered_from=row[5],
                        status_code=row[6],
                        title=row[7],
                        load_ms=row[8],
                        screenshot_evidence_id=row[9],
                        error=row[10],
                    )
                )
            return pages

    def _render_html(
        self, session: CrawlSession, findings: list[Finding], pages: list[PageRecord]
    ) -> str:
        """Render HTML report."""
        # Sort findings by severity
        severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
        findings_sorted = sorted(findings, key=lambda f: (severity_order.get(f.severity, 5), f.title))

        # Summary stats
        by_severity: dict[str, int] = {}
        by_status: dict[str, int] = {}
        by_detector: dict[str, int] = {}
        for f in findings:
            by_severity[f.severity] = by_severity.get(f.severity, 0) + 1
            by_status[f.status] = by_status.get(f.status, 0) + 1
            by_detector[f.detector] = by_detector.get(f.detector, 0) + 1

        # Build findings HTML
        findings_html = ""
        for f in findings_sorted:
            findings_html += self._render_finding(f)

        # Build pages HTML
        pages_html = ""
        for p in pages:
            pages_html += self._render_page(p)

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>BugHunter Report - {session.session_id}</title>
    <style>
        {self._get_css()}
    </style>
</head>
<body>
    <header>
        <h1>🕷️ BugHunter Scan Report</h1>
        <div class="meta">
            <span><strong>Session:</strong> {session.session_id}</span>
            <span><strong>Target:</strong> {session.scope.target_url}</span>
            <span><strong>Environment:</strong> {session.scope.environment}</span>
            <span><strong>Generated:</strong> {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}</span>
            <span><strong>Authorized by:</strong> {session.scope.authorized_by}</span>
        </div>
    </header>

    <section id="summary">
        <h2>Summary</h2>
        <div class="stats-grid">
            <div class="stat-card severity-critical">
                <div class="stat-value">{by_severity.get("critical", 0)}</div>
                <div class="stat-label">Critical</div>
            </div>
            <div class="stat-card severity-high">
                <div class="stat-value">{by_severity.get("high", 0)}</div>
                <div class="stat-label">High</div>
            </div>
            <div class="stat-card severity-medium">
                <div class="stat-value">{by_severity.get("medium", 0)}</div>
                <div class="stat-label">Medium</div>
            </div>
            <div class="stat-card severity-low">
                <div class="stat-value">{by_severity.get("low", 0)}</div>
                <div class="stat-label">Low</div>
            </div>
            <div class="stat-card severity-info">
                <div class="stat-value">{by_severity.get("info", 0)}</div>
                <div class="stat-label">Info</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{len(findings)}</div>
                <div class="stat-label">Total Findings</div>
            </div>
            <div class="stat-card">
                <div class="stat-value">{len(pages)}</div>
                <div class="stat-label">Pages Crawled</div>
            </div>
        </div>

        <h3>By Detector</h3>
        <div class="detector-stats">
            {''.join(f'<span class="detector-badge">{k}: {v}</span>' for k, v in by_detector.items())}
        </div>

        <h3>By Status</h3>
        <div class="status-stats">
            {''.join(f'<span class="status-badge status-{k}">{k}: {v}</span>' for k, v in by_status.items())}
        </div>
    </section>

    <section id="findings">
        <h2>Findings ({len(findings)})</h2>
        {findings_html or '<p class="empty">No findings detected.</p>'}
    </section>

    <section id="pages">
        <h2>Crawled Pages ({len(pages)})</h2>
        {pages_html}
    </section>

    <footer>
        <p>Generated by BugHunter Phase 1 — Autonomous Bug Discovery Agent</p>
    </footer>
</body>
</html>"""

    def _render_finding(self, f: Finding) -> str:
        """Render a single finding as HTML."""
        severity_class = f"severity-{f.severity}"
        status_class = f"status-{f.status}"

        evidence_html = ""
        if f.evidence_ids:
            evidence_html = f'<div class="finding-evidence">Evidence: {", ".join(f.evidence_ids)}</div>'

        return f"""
        <article class="finding {severity_class}">
            <header>
                <h3>{f.title}</h3>
                <div class="finding-meta">
                    <span class="badge {severity_class}">{f.severity.upper()}</span>
                    <span class="badge {status_class}">{f.status}</span>
                    <span class="badge detector-{f.detector}">{f.detector}</span>
                    <span class="badge">Confidence: {int(f.confidence * 100)}%</span>
                    <span class="badge">Count: {f.count}</span>
                </div>
            </header>
            <div class="finding-details">
                <div><strong>Rule:</strong> {f.rule_id}</div>
                <div><strong>URL:</strong> <a href="{f.page_url}" target="_blank">{f.page_url}</a></div>
                <div><strong>Description:</strong> {f.description}</div>
                {f'<div><strong>Element:</strong> <code>{f.element_locator}</code></div>' if f.element_locator else ''}
                {evidence_html}
                {f'<div><strong>Repro Steps:</strong><ol>{"".join(f"<li>{s}</li>" for s in f.repro_steps)}</ol></div>' if f.repro_steps else ''}
            </div>
        </article>"""

    def _render_page(self, p: PageRecord) -> str:
        """Render a single page as HTML."""
        status = "✓" if not p.error else "✗"
        error_html = f' <span class="error">({p.error})</span>' if p.error else ""
        return f"""
        <div class="page-entry">
            <span class="page-status">{status}</span>
            <a href="{p.final_url}" target="_blank">{p.title or p.final_url}</a>
            <span class="page-meta">depth={p.depth} · {p.load_ms}ms · {p.status_code or '?'}{error_html}</span>
        </div>"""

    def _get_css(self) -> str:
        return """
        * { box-sizing: border-box; }
        body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; line-height: 1.6; color: #333; max-width: 1200px; margin: 0 auto; padding: 20px; background: #fafafa; }
        header { background: #1a1a2e; color: white; padding: 30px; border-radius: 8px; margin-bottom: 30px; }
        header h1 { margin: 0 0 15px; font-size: 1.8em; }
        .meta { display: flex; flex-wrap: wrap; gap: 20px; font-size: 0.9em; opacity: 0.9; }
        section { background: white; padding: 25px; border-radius: 8px; margin-bottom: 25px; box-shadow: 0 1px 3px rgba(0,0,0,0.1); }
        h2 { margin-top: 0; border-bottom: 2px solid #eee; padding-bottom: 10px; }
        h3 { color: #555; }

        /* Stats Grid */
        .stats-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 15px; margin-bottom: 20px; }
        .stat-card { background: #f8f9fa; padding: 20px; border-radius: 6px; text-align: center; border-left: 4px solid #ddd; }
        .stat-value { font-size: 2em; font-weight: bold; }
        .stat-label { font-size: 0.85em; color: #666; margin-top: 4px; }
        .stat-card.severity-critical { border-color: #dc3545; } .stat-card.severity-critical .stat-value { color: #dc3545; }
        .stat-card.severity-high { border-color: #fd7e14; } .stat-card.severity-high .stat-value { color: #fd7e14; }
        .stat-card.severity-medium { border-color: #ffc107; } .stat-card.severity-medium .stat-value { color: #ffc107; }
        .stat-card.severity-low { border-color: #28a745; } .stat-card.severity-low .stat-value { color: #28a745; }
        .stat-card.severity-info { border-color: #17a2b8; } .stat-card.severity-info .stat-value { color: #17a2b8; }

        /* Badges */
        .badge { display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 600; text-transform: uppercase; margin-right: 6px; }
        .badge.severity-critical { background: #dc3545; color: white; }
        .badge.severity-high { background: #fd7e14; color: white; }
        .badge.severity-medium { background: #ffc107; color: #333; }
        .badge.severity-low { background: #28a745; color: white; }
        .badge.severity-info { background: #17a2b8; color: white; }
        .badge.status-candidate { background: #6c757d; color: white; }
        .badge.status-confirmed { background: #28a745; color: white; }
        .badge.status-flaky { background: #ffc107; color: #333; }
        .badge.status-not_reproduced { background: #6c757d; color: white; }
        .badge.status-rejected { background: #dc3545; color: white; }
        .badge.detector-console { background: #6f42c1; color: white; }
        .badge.detector-network { background: #20c997; color: white; }
        .badge.detector-image { background: #e83e8c; color: white; }
        .badge.detector-form { background: #17a2b8; color: white; }
        .badge.detector-a11y { background: #fd7e14; color: white; }
        .badge.detector-agent { background: #343a40; color: white; }

        .detector-stats, .status-stats { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 15px; }
        .detector-badge, .status-badge { background: #e9ecef; padding: 6px 12px; border-radius: 20px; font-size: 0.85em; }

        /* Findings */
        .finding { border: 1px solid #e0e0e0; border-radius: 6px; margin-bottom: 15px; overflow: hidden; }
        .finding.severity-critical { border-left: 5px solid #dc3545; }
        .finding.severity-high { border-left: 5px solid #fd7e14; }
        .finding.severity-medium { border-left: 5px solid #ffc107; }
        .finding.severity-low { border-left: 5px solid #28a745; }
        .finding.severity-info { border-left: 5px solid #17a2b8; }
        .finding header { background: #f8f9fa; padding: 15px; border-bottom: 1px solid #eee; }
        .finding header h3 { margin: 0 0 10px; font-size: 1.1em; }
        .finding-meta { display: flex; flex-wrap: wrap; gap: 6px; }
        .finding-details { padding: 15px; }
        .finding-details div { margin-bottom: 8px; }
        .finding-details code { background: #f1f1f1; padding: 2px 6px; border-radius: 3px; font-size: 0.9em; }
        .finding-details a { color: #0066cc; word-break: break-all; }
        .finding-details ol { margin: 8px 0; padding-left: 20px; }
        .finding-evidence { font-size: 0.85em; color: #666; margin-top: 10px; }

        /* Pages */
        .page-entry { display: flex; align-items: center; gap: 12px; padding: 10px; border-bottom: 1px solid #eee; }
        .page-entry:last-child { border-bottom: none; }
        .page-status { font-weight: bold; font-size: 1.1em; }
        .page-status:has-text("✗") { color: #dc3545; }
        .page-status:has-text("✓") { color: #28a745; }
        .page-entry a { flex: 1; color: #0066cc; text-decoration: none; }
        .page-entry a:hover { text-decoration: underline; }
        .page-meta { font-size: 0.85em; color: #666; }
        .error { color: #dc3545; }

        .empty { text-align: center; color: #999; padding: 40px; }
        footer { text-align: center; color: #999; font-size: 0.85em; padding: 20px; }
        """