"""Playwright browser manager — owns lifecycle, contexts, and event listeners."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from bughunter.models import ScopeConfig
from bughunter.browser.guard import NetworkGuard
from bughunter.scope import ScopePolicy

logger = logging.getLogger(__name__)


class BrowserManager:
    """
    Manages Playwright browser lifecycle.
    One browser instance per session, fresh context per replay.
    """

    def __init__(self, scope_config: ScopeConfig, storage_state_path: Optional[Path] = None) -> None:
        self.scope_config = scope_config
        self.storage_state_path = storage_state_path
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._main_context: Optional[BrowserContext] = None
        self._guard: Optional[NetworkGuard] = None
        self._scope_policy: Optional[ScopePolicy] = None

    async def __aenter__(self) -> BrowserManager:
        await self.start()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.stop()

    async def start(self) -> None:
        """Launch browser and create main context with Network Guard attached."""
        if self._browser is not None:
            return

        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-setuid-sandbox"],
        )

        # Create main context with optional storage state
        context_options = {
            "viewport": {"width": 1280, "height": 720},
            "ignore_https_errors": False,  # Security: don't ignore cert errors
        }
        if self.storage_state_path and self.storage_state_path.exists():
            context_options["storage_state"] = str(self.storage_state_path)

        self._main_context = await self._browser.new_context(**context_options)

        # Create ScopePolicy and attach Network Guard to main context
        self._scope_policy = ScopePolicy(self.scope_config)
        self._guard = NetworkGuard(self._scope_policy)
        
        def _route_handler(route):
            # Schedule the async handler
            asyncio.create_task(self._guard.handle_route(route))
        
        await self._main_context.route("**/*", _route_handler)

        # Set default timeouts
        self._main_context.set_default_navigation_timeout(30000)
        self._main_context.set_default_timeout(10000)

        logger.info("BrowserManager started with Network Guard")

    async def stop(self) -> None:
        """Clean shutdown of browser and Playwright."""
        if self._main_context:
            await self._main_context.close()
            self._main_context = None
        if self._browser:
            await self._browser.close()
            self._browser = None
        if self._playwright:
            await self._playwright.stop()
            self._playwright = None
        logger.info("BrowserManager stopped")

    @property
    def main_context(self) -> BrowserContext:
        """Get the main browser context (for crawling and exploration)."""
        if self._main_context is None:
            raise RuntimeError("BrowserManager not started")
        return self._main_context

    async def fresh_context(self) -> BrowserContext:
        """
        Create a fresh context for verification replay.
        Does NOT attach storage_state (clean slate).
        Network Guard IS attached.
        """
        if self._browser is None:
            raise RuntimeError("BrowserManager not started")

        context = await self._browser.new_context(
            viewport={"width": 1280, "height": 720},
            ignore_https_errors=False,
        )

        # Attach a fresh Network Guard instance
        guard = NetworkGuard(self._scope_policy)
        
        def _route_handler(route):
            asyncio.create_task(guard.handle_route(route))
        
        await context.route("**/*", _route_handler)

        context.set_default_navigation_timeout(30000)
        context.set_default_timeout(10000)

        return context

    async def new_page(self, context: Optional[BrowserContext] = None) -> "Page":
        """Create a new page in the given context (or main context)."""
        ctx = context or self.main_context
        return await ctx.new_page()

    @property
    def guard(self) -> NetworkGuard:
        """Access the Network Guard for statistics."""
        if self._guard is None:
            raise RuntimeError("BrowserManager not started")
        return self._guard