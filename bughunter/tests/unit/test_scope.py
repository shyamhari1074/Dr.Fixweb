"""Unit tests for ScopePolicy."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from bughunter.scope import ScopePolicy, validate_scope_file


@pytest.fixture
def valid_scope_toml() -> str:
    return """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test User, QA Engineer"
authorization_note = "Written approval dated 2026-01-15"
environment = "staging"
max_pages = 10
max_depth = 2
"""


def test_valid_scope_loads(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        assert policy.config.target_url == "https://example.com/"
        assert policy.config.allowed_origins == ["https://example.com"]
        assert policy.config.environment == "staging"
    finally:
        path.unlink()


def test_missing_authorized_by_fails() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = ""
authorization_note = "Note"
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        with pytest.raises(ValueError, match="authorized_by"):
            ScopePolicy.from_file(path)
    finally:
        path.unlink()


def test_target_not_in_allowed_origins_fails() -> None:
    toml = """
target_url = "https://other.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        with pytest.raises(ValueError, match="not in allowed_origins"):
            ScopePolicy.from_file(path)
    finally:
        path.unlink()


def test_check_navigation_same_origin_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_navigation("https://example.com/page")
        assert allowed is True
        assert reason == "allowed"
    finally:
        path.unlink()


def test_check_navigation_off_origin_denied(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_navigation("https://evil.com/page")
        assert allowed is False
        assert "blocked_offscope" in reason
    finally:
        path.unlink()


def test_check_navigation_javascript_denied(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_navigation("javascript:alert(1)")
        assert allowed is False
        assert "blocked_offscope" in reason
    finally:
        path.unlink()


def test_check_request_get_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "https://example.com/api", "fetch")
        assert allowed is True
    finally:
        path.unlink()


def test_check_request_post_denied_in_production() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "production"
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("POST", "https://example.com/api", "fetch")
        assert allowed is False
        assert "blocked_mutation" in reason
    finally:
        path.unlink()


def test_check_request_post_allowed_in_staging_with_flag() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
allow_mutating_requests = true
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("POST", "https://example.com/api", "fetch")
        assert allowed is True
        assert "allowed_mutation" in reason
    finally:
        path.unlink()


def test_check_request_cross_origin_post_denied() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
allow_mutating_requests = true
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("POST", "https://evil.com/api", "fetch")
        assert allowed is False
        assert "blocked_mutation" in reason
    finally:
        path.unlink()


def test_validate_scope_file_helper(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        valid, msg = validate_scope_file(path)
        assert valid is True
        assert msg == "valid"
    finally:
        path.unlink()


def test_validate_scope_file_missing() -> None:
    valid, msg = validate_scope_file(Path("/nonexistent/scope.toml"))
    assert valid is False
    assert "not found" in msg.lower()


# --- Redirect Chain Tests ---

def test_check_redirect_chain_same_origin_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_redirect_chain(
            "https://example.com/page1", "https://example.com/page2"
        )
        assert allowed is True
        assert reason == "allowed"
    finally:
        path.unlink()


def test_check_redirect_chain_cross_origin_denied(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_redirect_chain(
            "https://example.com/page", "https://evil.com/landing"
        )
        assert allowed is False
        assert "blocked_redirect" in reason
    finally:
        path.unlink()


def test_check_redirect_chain_original_off_origin_denied(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_redirect_chain(
            "https://evil.com/start", "https://example.com/page"
        )
        assert allowed is False
        assert "blocked_offscope" in reason
    finally:
        path.unlink()


# --- Exclude Pattern Tests ---

def test_check_navigation_exclude_pattern_denied() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
exclude_path_patterns = ["/admin/", "/api/private"]
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_navigation("https://example.com/admin/users")
        assert allowed is False
        assert "blocked_exclude" in reason

        allowed, reason = policy.check_navigation("https://example.com/api/private/data")
        assert allowed is False
        assert "blocked_exclude" in reason
    finally:
        path.unlink()


def test_check_navigation_exclude_pattern_allows_other_paths() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
exclude_path_patterns = ["/admin/"]
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_navigation("https://example.com/page")
        assert allowed is True
        assert reason == "allowed"

        allowed, reason = policy.check_navigation("https://example.com/public/data")
        assert allowed is True
        assert reason == "allowed"
    finally:
        path.unlink()


# --- Cross-Origin Subresource Tests ---

def test_check_request_cross_origin_script_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        # Scripts from CDNs should be allowed
        allowed, reason = policy.check_request("GET", "https://cdn.jsdelivr.net/npm/package.js", "script")
        assert allowed is True
        assert reason == "allowed_subresource"
    finally:
        path.unlink()


def test_check_request_cross_origin_stylesheet_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "https://fonts.googleapis.com/css?family=Roboto", "stylesheet")
        assert allowed is True
        assert reason == "allowed_subresource"
    finally:
        path.unlink()


def test_check_request_cross_origin_image_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "https://images.example.com/photo.jpg", "image")
        assert allowed is True
        assert reason == "allowed_subresource"
    finally:
        path.unlink()


def test_check_request_cross_origin_fetch_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "https://api.example.com/data", "fetch")
        assert allowed is True
        assert reason == "allowed_subresource"
    finally:
        path.unlink()


def test_check_request_cross_origin_websocket_allowed(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "wss://ws.example.com/socket", "websocket")
        assert allowed is True
        assert reason == "allowed_subresource"
    finally:
        path.unlink()


def test_check_request_unknown_resource_type_denied(valid_scope_toml: str) -> None:
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(valid_scope_toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        allowed, reason = policy.check_request("GET", "https://example.com/unknown", "unknown_type")
        assert allowed is False
        assert "blocked_unknown" in reason
    finally:
        path.unlink()