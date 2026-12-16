"""Unit tests for NetworkGuard — route interception and blocking."""

from __future__ import annotations

import asyncio
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from bughunter.browser.guard import NetworkGuard
from bughunter.scope import ScopePolicy


@pytest.fixture
def scope_policy() -> ScopePolicy:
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
        path = f.name

    policy = ScopePolicy.from_file(path)
    Path(path).unlink()
    return policy


@pytest.fixture
def network_guard(scope_policy: ScopePolicy) -> NetworkGuard:
    return NetworkGuard(scope_policy)


def make_mock_route(url: str, method: str = "GET", resource_type: str = "document") -> MagicMock:
    """Create a mock Playwright Route object."""
    request = MagicMock()
    request.url = url
    request.method = method
    request.resource_type = resource_type
    request.frame = MagicMock()
    request.frame.url = "https://example.com/page"

    route = MagicMock()
    route.request = request
    route.abort = AsyncMock()
    route.continue_ = AsyncMock()
    return route


@pytest.mark.asyncio
async def test_network_guard_allows_same_origin_document(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://example.com/page", "GET", "document")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_blocks_cross_origin_document(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://evil.com/page", "GET", "document")
    await network_guard.handle_route(route)
    route.abort.assert_awaited_once_with("blockedbyclient")
    route.continue_.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_blocks_cross_origin_post(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://evil.com/api", "POST", "fetch")
    await network_guard.handle_route(route)
    route.abort.assert_awaited_once_with("blockedbyclient")
    route.continue_.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_allows_cross_origin_script(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://cdn.jsdelivr.net/npm/package.js", "GET", "script")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_allows_cross_origin_stylesheet(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://fonts.googleapis.com/css", "GET", "stylesheet")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_allows_cross_origin_image(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://images.example.com/photo.jpg", "GET", "image")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_allows_cross_origin_fetch(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://api.example.com/data", "GET", "fetch")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_allows_data_urls(network_guard: NetworkGuard) -> None:
    route = make_mock_route("data:text/html,<html>", "GET", "document")
    await network_guard.handle_route(route)
    route.continue_.assert_awaited_once()
    route.abort.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_blocks_javascript_scheme(network_guard: NetworkGuard) -> None:
    route = make_mock_route("javascript:alert(1)", "GET", "document")
    await network_guard.handle_route(route)
    route.abort.assert_awaited_once_with("blockedbyclient")
    route.continue_.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_blocks_unknown_resource_type(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://example.com/unknown", "GET", "unknown_type")
    await network_guard.handle_route(route)
    route.abort.assert_awaited_once_with("blockedbyclient")
    route.continue_.assert_not_awaited()


@pytest.mark.asyncio
async def test_network_guard_counters_increment(network_guard: NetworkGuard) -> None:
    # Allow
    route = make_mock_route("https://example.com/page", "GET", "document")
    await network_guard.handle_route(route)

    # Block cross-origin document
    route2 = make_mock_route("https://evil.com/page", "GET", "document")
    await network_guard.handle_route(route2)

    # Block mutation
    route3 = make_mock_route("https://evil.com/api", "POST", "fetch")
    await network_guard.handle_route(route3)

    counters = network_guard.get_counters()
    assert counters["allowed"] == 1
    assert counters["blocked_offscope"] == 1
    assert counters["blocked_mutation"] == 1


@pytest.mark.asyncio
async def test_network_guard_blocked_requests_recorded(network_guard: NetworkGuard) -> None:
    route = make_mock_route("https://evil.com/page", "GET", "document")
    await network_guard.handle_route(route)

    blocked = network_guard.get_blocked_requests()
    assert len(blocked) == 1
    assert blocked[0].url == "https://evil.com/page"
    assert blocked[0].method == "GET"
    assert blocked[0].resource_type == "document"
    assert "blocked_offscope" in blocked[0].reason
    assert blocked[0].frame_url == "https://example.com/page"

    # Buffer should be cleared
    blocked2 = network_guard.get_blocked_requests()
    assert len(blocked2) == 0


@pytest.mark.asyncio
async def test_network_guard_production_blocks_mutations() -> None:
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
        guard = NetworkGuard(policy)

        route = make_mock_route("https://example.com/api", "POST", "fetch")
        await guard.handle_route(route)
        route.abort.assert_awaited_once_with("blockedbyclient")
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_network_guard_staging_allows_mutations_with_flag() -> None:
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
        guard = NetworkGuard(policy)

        route = make_mock_route("https://example.com/api", "POST", "fetch")
        await guard.handle_route(route)
        route.continue_.assert_awaited_once()
    finally:
        Path(path).unlink()


@pytest.mark.asyncio
async def test_network_guard_staging_denies_mutations_without_flag() -> None:
    toml = """
target_url = "https://example.com/"
allowed_origins = ["https://example.com"]
authorized_by = "Test"
authorization_note = "Note"
environment = "staging"
allow_mutating_requests = false
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".toml", delete=False) as f:
        f.write(toml)
        path = Path(f.name)

    try:
        policy = ScopePolicy.from_file(path)
        guard = NetworkGuard(policy)

        route = make_mock_route("https://example.com/api", "POST", "fetch")
        await guard.handle_route(route)
        route.abort.assert_awaited_once_with("blockedbyclient")
    finally:
        Path(path).unlink()