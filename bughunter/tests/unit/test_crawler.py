"""Unit tests for URL normalization and crawl logic."""

from __future__ import annotations

import pytest

from bughunter.scope import ScopePolicy
from bughunter.crawl.crawler import URLNormalizer


@pytest.fixture
def scope_policy() -> ScopePolicy:
    toml = """
target_url = "https://example.com/base/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
"""
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = f.name

    policy = ScopePolicy.from_file(path)
    return policy


def test_normalize_relative_url(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    assert normalizer.normalize("/page") == "https://example.com/page"
    assert normalizer.normalize("page") == "https://example.com/base/page"
    assert normalizer.normalize("../other") == "https://example.com/other"


def test_normalize_absolute_url(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    assert normalizer.normalize("https://example.com/page#section") == "https://example.com/page"
    assert normalizer.normalize("https://example.com/page?query=1") == "https://example.com/page?query=1"


def test_normalize_protocol_relative(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    assert normalizer.normalize("//example.com/page") == "https://example.com/page"


def test_is_crawlable_same_origin(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    allowed, reason = normalizer.is_crawlable("https://example.com/page", set())
    assert allowed is True
    assert reason == "allowed"


def test_is_crawlable_off_origin(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    allowed, reason = normalizer.is_crawlable("https://evil.com/page", set())
    assert allowed is False
    assert "blocked_offscope" in reason


def test_is_crawlable_static_file(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    allowed, reason = normalizer.is_crawlable("https://example.com/image.png", set())
    assert allowed is False
    assert reason == "static_file"


def test_is_crawlable_javascript(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    allowed, reason = normalizer.is_crawlable("javascript:void(0)", set())
    assert allowed is False
    # javascript: URLs are caught by non-http scheme check first
    assert reason == "non_http_scheme"


def test_is_crawlable_visited(scope_policy: ScopePolicy) -> None:
    normalizer = URLNormalizer("https://example.com/base/", scope_policy)
    visited = {"https://example.com/page"}
    allowed, reason = normalizer.is_crawlable("https://example.com/page", visited)
    assert allowed is False
    assert reason == "already_visited"