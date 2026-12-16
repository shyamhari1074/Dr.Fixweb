"""SQLite session store and evidence file management."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from bughunter.models import CrawlSession, Finding, PageRecord, ActionRecord, Evidence

logger = logging.getLogger(__name__)


SCHEMA_VERSION = 1

SESSION_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    stop_reason TEXT,
    scope_json TEXT NOT NULL,
    tool_versions_json TEXT,
    llm_roles_json TEXT,
    llm_mode TEXT,
    counters_json TEXT,
    schema_version INTEGER DEFAULT {SCHEMA_VERSION}
);

CREATE TABLE IF NOT EXISTS pages (
    page_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    url TEXT NOT NULL,
    final_url TEXT,
    depth INTEGER,
    discovered_from TEXT,
    status_code INTEGER,
    title TEXT,
    load_ms INTEGER,
    screenshot_evidence_id TEXT,
    error TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

CREATE TABLE IF NOT EXISTS actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    step INTEGER NOT NULL,
    session_id TEXT NOT NULL,
    page_id TEXT,
    kind TEXT NOT NULL,
    element_id TEXT,
    locator_json TEXT,
    value_class TEXT,
    llm_reason TEXT,
    policy TEXT,
    policy_reason TEXT,
    url_before TEXT,
    url_after TEXT,
    outcome TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    detector TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    title TEXT,
    description TEXT,
    page_url TEXT,
    element_locator TEXT,
    severity TEXT,
    confidence REAL,
    status TEXT,
    count INTEGER DEFAULT 1,
    occurrences_json TEXT,
    repro_steps_json TEXT,
    repro_trace_id TEXT,
    evidence_ids_json TEXT,
    llm_notes_json TEXT,
    first_seen TEXT,
    last_seen TEXT,
    FOREIGN KEY (session_id) REFERENCES sessions(session_id)
);

CREATE TABLE IF NOT EXISTS evidence (
    evidence_id TEXT PRIMARY KEY,
    finding_ids_json TEXT NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER,
    redacted INTEGER DEFAULT 0,
    sensitive INTEGER DEFAULT 1,
    created_at TEXT DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_pages_session ON pages(session_id);
CREATE INDEX IF NOT EXISTS idx_actions_session ON actions(session_id);
CREATE INDEX IF NOT EXISTS idx_findings_session ON findings(session_id);
CREATE INDEX IF NOT EXISTS idx_findings_fingerprint ON findings(fingerprint);
CREATE INDEX IF NOT EXISTS idx_evidence_finding ON evidence(evidence_id);
"""


@dataclass
class SessionStore:
    """SQLite-backed session store."""

    session_dir: Path
    _conn: Optional[sqlite3.Connection] = None

    def __post_init__(self) -> None:
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.session_dir / "session.sqlite"
        self._init_db()

    def _init_db(self) -> None:
        """Initialize database schema."""
        self._conn = sqlite3.connect(self.db_path)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.executescript(SESSION_SCHEMA)
        self._conn.commit()

    @contextmanager
    def _txn(self):
        """Transaction context manager."""
        assert self._conn is not None
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def create_session(self, session: CrawlSession) -> None:
        """Create a new session record."""
        with self._txn() as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, started_at, finished_at, status, stop_reason,
                    scope_json, tool_versions_json, llm_roles_json, llm_mode, counters_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session.session_id,
                    session.started_at.isoformat(),
                    session.finished_at.isoformat() if session.finished_at else None,
                    session.status,
                    session.stop_reason,
                    session.scope.model_dump_json(),
                    json.dumps(session.tool_versions),
                    json.dumps(session.llm_roles),
                    session.llm_mode,
                    json.dumps(session.counters),
                ),
            )

    def update_session(self, session: CrawlSession) -> None:
        """Update session record."""
        with self._txn() as conn:
            conn.execute(
                """
                UPDATE sessions SET finished_at=?, status=?, stop_reason=?, counters_json=?
                WHERE session_id=?
                """,
                (
                    session.finished_at.isoformat() if session.finished_at else None,
                    session.status,
                    session.stop_reason,
                    json.dumps(session.counters),
                    session.session_id,
                ),
            )

    def get_session(self, session_id: str) -> Optional[CrawlSession]:
        """Load session by ID."""
        with self._txn() as conn:
            cursor = conn.execute(
                "SELECT * FROM sessions WHERE session_id=?", (session_id,)
            )
            row = cursor.fetchone()
            if not row:
                return None

            import datetime
            from bughunter.models import ScopeConfig

            return CrawlSession(
                session_id=row[0],
                started_at=datetime.datetime.fromisoformat(row[1]),
                finished_at=datetime.datetime.fromisoformat(row[2]) if row[2] else None,
                status=row[3],
                stop_reason=row[4],
                scope=ScopeConfig.model_validate_json(row[5]),
                tool_versions=json.loads(row[6]) if row[6] else {},
                llm_roles=json.loads(row[7]) if row[7] else {},
                llm_mode=row[8],
                counters=json.loads(row[9]) if row[9] else {},
            )

    def save_page(self, page: PageRecord) -> None:
        """Save or update a page record."""
        with self._txn() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO pages (page_id, session_id, url, final_url, depth,
                    discovered_from, status_code, title, load_ms, screenshot_evidence_id, error)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    page.page_id,
                    page.session_id,
                    page.url,
                    page.final_url,
                    page.depth,
                    page.discovered_from,
                    page.status_code,
                    page.title,
                    page.load_ms,
                    page.screenshot_evidence_id,
                    page.error,
                ),
            )

    def save_action(self, action: ActionRecord) -> None:
        """Save an action record."""
        with self._txn() as conn:
            conn.execute(
                """
                INSERT INTO actions (step, session_id, page_id, kind, element_id,
                    locator_json, value_class, llm_reason, policy, policy_reason,
                    url_before, url_after, outcome)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    action.step,
                    action.session_id,
                    action.page_id,
                    action.kind,
                    action.element_id,
                    json.dumps(action.locator) if action.locator else None,
                    action.value_class,
                    action.llm_reason,
                    action.policy,
                    action.policy_reason,
                    action.url_before,
                    action.url_after,
                    action.outcome,
                ),
            )

    def save_finding(self, finding: Finding) -> None:
        """Save or update a finding (upsert by fingerprint)."""
        with self._txn() as conn:
            # Check if finding with same fingerprint exists
            cursor = conn.execute(
                "SELECT finding_id, count, occurrences_json FROM findings WHERE fingerprint=? AND session_id=?",
                (finding.fingerprint, finding.session_id),
            )
            existing = cursor.fetchone()

            if existing:
                # Update existing finding
                existing_id, existing_count, existing_occurrences = existing
                occurrences = json.loads(existing_occurrences) if existing_occurrences else []
                # Add new occurrence
                occurrences.append(
                    {
                        "page_url": finding.page_url,
                        "step": finding.occurrences[0].step if finding.occurrences else None,
                        "seen_at": finding.last_seen.isoformat(),
                    }
                )
                conn.execute(
                    """
                    UPDATE findings SET count=?, occurrences_json=?, last_seen=?, evidence_ids_json=?
                    WHERE finding_id=?
                    """,
                    (
                        existing_count + 1,
                        json.dumps(occurrences),
                        finding.last_seen.isoformat(),
                        json.dumps(finding.evidence_ids),
                        existing_id,
                    ),
                )
            else:
                # Insert new finding
                conn.execute(
                    """
                    INSERT INTO findings (finding_id, session_id, fingerprint, detector, rule_id,
                        title, description, page_url, element_locator, severity, confidence,
                        status, count, occurrences_json, repro_steps_json, repro_trace_id,
                        evidence_ids_json, llm_notes_json, first_seen, last_seen)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        finding.finding_id,
                        finding.session_id,
                        finding.fingerprint,
                        finding.detector,
                        finding.rule_id,
                        finding.title,
                        finding.description,
                        finding.page_url,
                        finding.element_locator,
                        finding.severity,
                        finding.confidence,
                        finding.status,
                        finding.count,
                        json.dumps([o.model_dump() for o in finding.occurrences]),
                        json.dumps(finding.repro_steps),
                        finding.repro_trace_id,
                        json.dumps(finding.evidence_ids),
                        finding.llm_notes.model_dump_json() if finding.llm_notes else None,
                        finding.first_seen.isoformat(),
                        finding.last_seen.isoformat(),
                    ),
                )

    def save_evidence(self, evidence: Evidence) -> None:
        """Save evidence record."""
        with self._txn() as conn:
            conn.execute(
                """
                INSERT INTO evidence (evidence_id, finding_ids_json, kind, path, sha256,
                    size_bytes, redacted, sensitive)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    evidence.evidence_id,
                    json.dumps(evidence.finding_ids),
                    evidence.kind,
                    evidence.path,
                    evidence.sha256,
                    evidence.size_bytes,
                    1 if evidence.redacted else 0,
                    1 if evidence.sensitive else 0,
                ),
            )

    def get_findings(self, session_id: str) -> list[Finding]:
        """Load all findings for a session."""
        with self._txn() as conn:
            cursor = conn.execute(
                "SELECT * FROM findings WHERE session_id=?", (session_id,)
            )
            findings = []
            for row in cursor.fetchall():
                import datetime
                from bughunter.models import LLMNotes, Occurrence

                occurrences = []
                if row[13]:
                    for o in json.loads(row[13]):
                        occurrences.append(
                            Occurrence(
                                page_url=o["page_url"],
                                step=o["step"],
                                seen_at=datetime.datetime.fromisoformat(o["seen_at"]),
                            )
                        )

                llm_notes = None
                if row[17]:
                    llm_notes = LLMNotes.model_validate_json(row[17])

                findings.append(
                    Finding(
                        finding_id=row[0],
                        fingerprint=row[2],
                        session_id=row[1],
                        detector=row[3],
                        rule_id=row[4],
                        title=row[5],
                        description=row[6],
                        page_url=row[7],
                        element_locator=row[8],
                        severity=row[9],
                        confidence=row[10],
                        status=row[11],
                        count=row[12],
                        occurrences=occurrences,
                        repro_steps=json.loads(row[14]) if row[14] else [],
                        repro_trace_id=row[15],
                        evidence_ids=json.loads(row[16]) if row[16] else [],
                        llm_notes=llm_notes,
                        first_seen=datetime.datetime.fromisoformat(row[18]),
                        last_seen=datetime.datetime.fromisoformat(row[19]),
                    )
                )
            return findings

    def close(self) -> None:
        """Close database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None


class EvidenceStore:
    """Manages evidence files on disk."""

    def __init__(self, session_dir: Path) -> None:
        self.session_dir = session_dir
        self.evidence_dir = session_dir / "evidence"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

    async def save_screenshot(self, page: Any, prefix: str = "screenshot") -> Evidence:
        """Save a full-page screenshot (async)."""
        import datetime

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{prefix}_{timestamp}.png"
        filepath = self.evidence_dir / filename

        await page.screenshot(path=str(filepath), full_page=True)

        content = filepath.read_bytes()
        sha256 = hashlib.sha256(content).hexdigest()

        return Evidence(
            evidence_id=sha256[:16],
            finding_ids=[],
            kind="screenshot",
            path=f"evidence/{filename}",
            sha256=sha256,
            size_bytes=len(content),
            redacted=False,
            sensitive=True,
            created_at=datetime.datetime.now(),
        )

    def save_json(self, data: dict, prefix: str = "data") -> Evidence:
        """Save JSON data as evidence."""
        import datetime

        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{prefix}_{timestamp}.json"
        filepath = self.evidence_dir / filename

        content = json.dumps(data, indent=2).encode()
        filepath.write_bytes(content)

        sha256 = hashlib.sha256(content).hexdigest()

        return Evidence(
            evidence_id=sha256[:16],
            finding_ids=[],
            kind="dom_snippet",
            path=f"evidence/{filename}",
            sha256=sha256,
            size_bytes=len(content),
            redacted=True,
            sensitive=False,
            created_at=datetime.datetime.now(),
        )