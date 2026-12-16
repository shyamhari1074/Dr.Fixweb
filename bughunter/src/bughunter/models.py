"""All Pydantic data models for BugHunter."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


# ── Scope & Authorization ──────────────────────────────────────────────────────


class ScopeConfig(BaseModel):
    """Authorization and crawl scope configuration."""

    target_url: str
    allowed_origins: list[str]  # exact origins, e.g. 'https://example.com:443'
    authorized_by: str  # required, non-empty
    authorization_note: str  # required: how permission was given
    environment: Literal["production", "staging", "test"] = "production"
    allow_mutating_requests: bool = False  # honoured only when environment != 'production'
    max_depth: int = 3
    max_pages: int = 50
    max_steps: int = 80
    max_wall_seconds: int = 1800
    min_request_interval_ms: int = 500
    respect_robots_txt: bool = True
    exclude_path_patterns: list[str] = []
    storage_state_path: str | None = None  # never sent to the LLM


# ── Session & Run Records ──────────────────────────────────────────────────────


class CrawlSession(BaseModel):
    """Persistent session record."""

    session_id: str
    started_at: datetime
    finished_at: datetime | None = None
    status: Literal["running", "completed", "aborted", "refused"]
    stop_reason: str | None = None
    scope: ScopeConfig  # stored with secrets removed
    tool_versions: dict[str, str]  # bughunter, playwright, chromium, axe-core
    llm_roles: dict[str, str]  # role -> provider:model_id actually used
    llm_mode: Literal["full", "degraded", "deterministic_only"]
    counters: dict[str, int]  # pages, steps, llm_calls, blocked_requests, ...


class PageRecord(BaseModel):
    """Record of a crawled page."""

    page_id: str
    session_id: str
    url: str  # normalized
    final_url: str
    depth: int
    discovered_from: str | None
    status_code: int | None
    title: str
    load_ms: int | None
    screenshot_evidence_id: str | None
    error: str | None
    links: list[str] = []  # extracted hrefs from <a> tags


class ActionRecord(BaseModel):
    """Record of an agent action."""

    step: int
    session_id: str
    page_id: str
    kind: Literal[
        "navigate",
        "click",
        "type",
        "select",
        "press",
        "scroll",
        "hover",
        "back",
        "submit_get",
        "record_hypothesis",
        "finish",
    ]
    element_id: str | None
    locator: dict[str, str] | None  # role, accessible name, css fallback
    value_class: str | None  # e.g. 'empty', 'long_text', 'synthetic_email'; never the raw value
    llm_reason: str | None  # truncated, redacted
    policy: Literal["allowed", "denied"]
    policy_reason: str | None
    url_before: str
    url_after: str | None
    outcome: Literal["ok", "error", "blocked_by_guard"]


class Occurrence(BaseModel):
    """A single occurrence of a finding."""

    page_url: str
    step: int | None
    seen_at: datetime


class LLMNotes(BaseModel):
    """LLM-provided interpretation of a finding."""

    hypothesis: str
    user_impact: str
    severity_adjustment: Literal[-1, 0, 1] = 0
    reason: str
    model_id: str


# ── Findings & Evidence ────────────────────────────────────────────────────────


class Finding(BaseModel):
    """A discovered issue with verification status."""

    finding_id: str
    fingerprint: str  # hash of detector + rule + normalized target + normalized message
    session_id: str
    detector: Literal["console", "network", "image", "form", "a11y", "agent"]
    rule_id: str  # e.g. 'http_5xx_document', 'axe:color-contrast'
    title: str
    description: str  # redacted
    page_url: str
    element_locator: str | None
    severity: Literal["critical", "high", "medium", "low", "info"]
    confidence: float = Field(ge=0, le=1)
    status: Literal["candidate", "confirmed", "flaky", "not_reproduced", "guard_induced", "rejected"]
    count: int = 1
    occurrences: list[Occurrence] = []
    repro_steps: list[str] = []  # human-readable, from the action trace
    repro_trace_id: str | None = None
    evidence_ids: list[str] = []
    llm_notes: LLMNotes | None = None
    first_seen: datetime
    last_seen: datetime


class Evidence(BaseModel):
    """Supporting evidence for findings."""

    evidence_id: str
    finding_ids: list[str]
    kind: Literal["screenshot", "dom_snippet", "console_log", "network_entry", "axe_result", "trace_zip", "action_trace"]
    path: str  # relative to the session folder
    sha256: str
    size_bytes: int
    redacted: bool
    sensitive: bool  # screenshots and traces are always True
    created_at: datetime


class VerificationResult(BaseModel):
    """Result of reproducing a finding in a fresh context."""

    finding_id: str
    attempts: int
    reproduced: int
    outcome: Literal["confirmed", "flaky", "not_reproduced", "not_replayable"]
    trace_evidence_id: str | None
    notes: str | None


# ── Reports ────────────────────────────────────────────────────────────────────


class Report(BaseModel):
    """Complete scan report."""

    schema_version: str
    generated_at: datetime
    session: CrawlSession
    summary: dict[str, dict[str, int]]  # by severity, by status, by detector
    findings: list[Finding]
    pages: list[PageRecord]
    limitations: list[str]  # pages skipped, LLM degraded, a11y failures, etc.


# ── LLM Interaction ────────────────────────────────────────────────────────────


class Action(BaseModel):
    """An action proposed by the LLM."""

    kind: Literal[
        "navigate",
        "click",
        "type",
        "select",
        "press",
        "scroll",
        "hover",
        "back",
        "submit_get",
        "record_hypothesis",
        "finish",
    ]
    element_id: str | None = None
    queue_index: int | None = None
    value_class: str | None = None
    reason: str


class Observation(BaseModel):
    """Structured observation of the current page state."""

    url: str
    title: str
    elements: list[ElementSnapshot]
    forms: list[FormSnapshot]
    console_errors_count: int
    network_errors_count: int


class ElementSnapshot(BaseModel):
    """A visible interactive element with a BugHunter-minted ID."""

    element_id: str  # e.g., "e1", "e2"
    tag: str
    role: str | None
    accessible_name: str | None
    text: str | None
    selector: str
    input_type: str | None
    is_visible: bool
    is_enabled: bool
    bbox: tuple[int, int, int, int] | None


class FormSnapshot(BaseModel):
    """A form with its fields."""

    selector: str
    action: str
    method: str
    fields: list[FormFieldSnapshot]


class FormFieldSnapshot(BaseModel):
    """A single form field."""

    selector: str
    name: str
    field_type: str
    label: str | None
    placeholder: str | None
    required: bool
    autocomplete: str | None
    value_class: str | None


# ── LLM Provider Config ────────────────────────────────────────────────────────


class LLMProviderConfig(BaseModel):
    """Configuration for a single LLM provider."""

    provider: Literal["openai_compat", "gemini"]
    base_url: str
    model: str
    api_key_env: str
    temperature: float = 0.2
    timeout_s: int = 30
    max_retries: int = 3


class LLMConfig(BaseModel):
    """LLM configuration with fallback chain."""

    planner: LLMProviderConfig
    fallback_1: LLMProviderConfig | None = None
    fallback_2: LLMProviderConfig | None = None