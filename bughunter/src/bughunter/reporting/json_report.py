"""JSON report generator for BugHunter."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from bughunter.models import CrawlSession, Finding, PageRecord, Report
from bughunter.store.db import SessionStore, EvidenceStore


class JSONReporter:
    """Generates JSON report from session data."""

    def __init__(self, session_store: SessionStore, evidence_store: EvidenceStore) -> None:
        self.session_store = session_store
        self.evidence_store = evidence_store

    def generate(self, session_id: str, output_path: Path | None = None) -> dict[str, Any]:
        """Generate JSON report for a session."""
        session = self.session_store.get_session(session_id)
        if not session:
            raise ValueError(f"Session not found: {session_id}")

        findings = self.session_store.get_findings(session_id)
        pages = self._get_pages(session_id)

        # Build summary
        summary = self._build_summary(findings)

        # Build limitations
        limitations = self._build_limitations(session, pages, findings)

        report = Report(
            schema_version="1.0",
            generated_at=datetime.now(UTC),
            session=session,
            summary=summary,
            findings=findings,
            pages=pages,
            limitations=limitations,
        )

        report_dict = report.model_dump(mode="json")

        if output_path:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(report_dict, indent=2, default=str))

        return report_dict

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

    def _build_summary(self, findings: list[Finding]) -> dict[str, dict[str, int]]:
        """Build summary statistics."""
        by_severity: dict[str, int] = {}
        by_status: dict[str, int] = {}
        by_detector: dict[str, int] = {}

        for f in findings:
            by_severity[f.severity] = by_severity.get(f.severity, 0) + 1
            by_status[f.status] = by_status.get(f.status, 0) + 1
            by_detector[f.detector] = by_detector.get(f.detector, 0) + 1

        return {
            "by_severity": by_severity,
            "by_status": by_status,
            "by_detector": by_detector,
        }

    def _build_limitations(
        self, session: CrawlSession, pages: list[PageRecord], findings: list[Finding]
    ) -> list[str]:
        """Build list of scan limitations."""
        limitations = []

        failed_pages = [p for p in pages if p.error]
        if failed_pages:
            limitations.append(f"{len(failed_pages)} page(s) failed to load")

        if session.counters.get("llm_calls", 0) == 0:
            limitations.append("LLM exploration skipped (no API keys configured)")

        a11y_failures = [f for f in findings if f.detector == "a11y" and f.status == "candidate"]
        if a11y_failures:
            limitations.append("axe-core accessibility audit may be incomplete")

        skipped_pages = session.scope.max_pages - len(pages)
        if skipped_pages > 0:
            limitations.append(f"Crawl limited to {len(pages)} pages ({skipped_pages} more available)")

        return limitations