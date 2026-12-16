"""Unit tests for reporting module."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from bughunter.models import CrawlSession, Finding, ScopeConfig
from bughunter.reporting import JSONReporter, HTMLReporter
from bughunter.store.db import SessionStore, EvidenceStore


@pytest.fixture
def stores():
    """Create session and evidence stores with shared temp dir."""
    tmp = tempfile.mkdtemp()
    session_dir = Path(tmp)
    session_store = SessionStore(session_dir)
    evidence_store = EvidenceStore(session_dir)
    yield session_store, evidence_store
    session_store.close()
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)


@pytest.fixture
def sample_session(stores: tuple[SessionStore, EvidenceStore]) -> CrawlSession:
    session_store, _ = stores
    scope = ScopeConfig(
        target_url="https://example.com/",
        allowed_origins=["https://example.com"],
        authorized_by="Test",
        authorization_note="Test note",
        environment="test",
    )
    session = CrawlSession(
        session_id="test_session_123",
        started_at=__import__("datetime").datetime.now(),
        finished_at=None,
        status="running",
        scope=scope,
        tool_versions={"bughunter": "0.1.0"},
        llm_roles={},
        llm_mode="deterministic_only",
        counters={},
    )
    session_store.create_session(session)
    return session


@pytest.fixture
def sample_findings(sample_session: CrawlSession) -> list[Finding]:
    findings = [
        Finding(
            finding_id="console-abc123",
            fingerprint="console:error:TypeError: Cannot read property",
            session_id=sample_session.session_id,
            detector="console",
            rule_id="console_error",
            title="Console Error",
            description="TypeError: Cannot read property 'x' of undefined",
            page_url="https://example.com/page1",
            element_locator=None,
            severity="high",
            confidence=0.95,
            status="confirmed",
            count=1,
            occurrences=[],
            repro_steps=[],
            evidence_ids=["ev123"],
            first_seen=__import__("datetime").datetime.now(),
            last_seen=__import__("datetime").datetime.now(),
        ),
        Finding(
            finding_id="network-def456",
            fingerprint="network:GET:404:https://example.com/missing.png",
            session_id=sample_session.session_id,
            detector="network",
            rule_id="http_4xx",
            title="HTTP 404 GET",
            description="GET https://example.com/missing.png → 404 Not Found",
            page_url="https://example.com/page1",
            element_locator=None,
            severity="medium",
            confidence=0.95,
            status="confirmed",
            count=2,
            occurrences=[],
            repro_steps=[],
            evidence_ids=["ev456"],
            first_seen=__import__("datetime").datetime.now(),
            last_seen=__import__("datetime").datetime.now(),
        ),
        Finding(
            finding_id="a11y-ghi789",
            fingerprint="a11y:color-contrast:div.content",
            session_id=sample_session.session_id,
            detector="a11y",
            rule_id="axe:color-contrast",
            title="Accessibility: Color Contrast",
            description="Insufficient contrast ratio (Impact: serious)",
            page_url="https://example.com/page2",
            element_locator="div.content",
            severity="high",
            confidence=0.9,
            status="confirmed",
            count=1,
            occurrences=[],
            repro_steps=[],
            evidence_ids=["ev789"],
            first_seen=__import__("datetime").datetime.now(),
            last_seen=__import__("datetime").datetime.now(),
        ),
    ]
    return findings


def test_json_reporter_generates_report(
    stores: tuple[SessionStore, EvidenceStore],
    sample_session: CrawlSession,
    sample_findings: list[Finding],
) -> None:
    session_store, evidence_store = stores
    for f in sample_findings:
        session_store.save_finding(f)

    reporter = JSONReporter(session_store, evidence_store)
    report = reporter.generate(sample_session.session_id)

    assert "schema_version" in report
    assert report["session"]["session_id"] == sample_session.session_id
    assert len(report["findings"]) == 3
    assert "summary" in report
    assert report["summary"]["by_severity"]["high"] == 2
    assert report["summary"]["by_severity"]["medium"] == 1
    assert report["summary"]["by_detector"]["console"] == 1
    assert report["summary"]["by_detector"]["network"] == 1
    assert report["summary"]["by_detector"]["a11y"] == 1


def test_json_reporter_writes_file(
    stores: tuple[SessionStore, EvidenceStore],
    sample_session: CrawlSession,
    sample_findings: list[Finding],
) -> None:
    session_store, evidence_store = stores
    for f in sample_findings:
        session_store.save_finding(f)

    reporter = JSONReporter(session_store, evidence_store)
    output_path = Path(session_store.session_dir) / "test_report.json"
    reporter.generate(sample_session.session_id, output_path)

    assert output_path.exists()
    import json
    with output_path.open() as f:
        data = json.load(f)
    assert data["session"]["session_id"] == sample_session.session_id


def test_html_reporter_generates_report(
    stores: tuple[SessionStore, EvidenceStore],
    sample_session: CrawlSession,
    sample_findings: list[Finding],
) -> None:
    session_store, evidence_store = stores
    for f in sample_findings:
        session_store.save_finding(f)

    reporter = HTMLReporter(session_store, evidence_store)
    html = reporter.generate(sample_session.session_id)

    assert "<!DOCTYPE html>" in html
    assert "BugHunter Scan Report" in html
    assert sample_session.session_id in html
    assert "Console Error" in html
    assert "HTTP 404 GET" in html
    assert "Color Contrast" in html
    assert "severity-high" in html
    assert "severity-medium" in html


def test_html_reporter_writes_file(
    stores: tuple[SessionStore, EvidenceStore],
    sample_session: CrawlSession,
    sample_findings: list[Finding],
) -> None:
    session_store, evidence_store = stores
    for f in sample_findings:
        session_store.save_finding(f)

    reporter = HTMLReporter(session_store, evidence_store)
    output_path = Path(session_store.session_dir) / "test_report.html"
    reporter.generate(sample_session.session_id, output_path)

    assert output_path.exists()
    content = output_path.read_text()
    assert "BugHunter Scan Report" in content


def test_empty_findings_report(
    stores: tuple[SessionStore, EvidenceStore],
    sample_session: CrawlSession,
) -> None:
    session_store, evidence_store = stores
    reporter = JSONReporter(session_store, evidence_store)
    report = reporter.generate(sample_session.session_id)

    assert report["summary"]["by_severity"] == {}
    assert report["summary"]["by_detector"] == {}
    assert len(report["findings"]) == 0

    html_reporter = HTMLReporter(session_store, evidence_store)
    html = html_reporter.generate(sample_session.session_id)
    assert "No findings detected" in html