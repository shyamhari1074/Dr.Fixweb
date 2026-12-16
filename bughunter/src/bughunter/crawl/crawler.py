"""BFS crawler with depth, page, time and rate limits."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator, Optional
from urllib.parse import urljoin, urlparse

from playwright.async_api import BrowserContext, Page, Response

from bughunter.models import PageRecord, ScopeConfig
from bughunter.scope import ScopePolicy

logger = logging.getLogger(__name__)


@dataclass
class CrawlStats:
    """Crawler statistics."""

    pages_crawled: int = 0
    pages_failed: int = 0
    urls_enqueued: int = 0
    urls_skipped_offscope: int = 0
    urls_skipped_exclude: int = 0
    urls_skipped_visited: int = 0
    urls_skipped_static: int = 0
    start_time: float = field(default_factory=time.time)
    total_load_ms: int = 0

    @property
    def elapsed_seconds(self) -> float:
        return time.time() - self.start_time


class URLNormalizer:
    """Normalizes and validates URLs for crawling."""

    SKIP_EXTENSIONS = {
        ".pdf",
        ".zip",
        ".jpg",
        ".jpeg",
        ".png",
        ".gif",
        ".svg",
        ".ico",
        ".css",
        ".js",
        ".woff",
        ".woff2",
        ".ttf",
        ".eot",
        ".map",
        ".txt",
        ".xml",
        ".json",
        ".rss",
        ".atom",
    }

    def __init__(self, base_url: str, scope_policy: ScopePolicy) -> None:
        self.base_url = base_url
        self.base_parsed = urlparse(base_url)
        self.scope_policy = scope_policy

    def normalize(self, url: str) -> str:
        """Normalize a potentially relative URL to absolute, strip fragment."""
        if url.startswith("//"):
            return f"{self.base_parsed.scheme}:{url}"
        if not url.startswith(("http://", "https://")):
            url = urljoin(self.base_url, url)

        parsed = urlparse(url)
        # Strip fragment
        return parsed._replace(fragment="").geturl()

    def is_crawlable(self, url: str, visited: set[str]) -> tuple[bool, str]:
        """
        Check if a URL should be crawled.
        Returns (allowed, reason).
        """
        if url in visited:
            return False, "already_visited"

        parsed = urlparse(url)

        # Skip non-http schemes
        if parsed.scheme not in ("http", "https"):
            return False, "non_http_scheme"

        # Skip anchors and javascript
        if url.startswith("#") or url.startswith("javascript:"):
            return False, "anchor_or_javascript"

        # Skip static file extensions
        path = parsed.path.lower()
        if any(path.endswith(ext) for ext in self.SKIP_EXTENSIONS):
            return False, "static_file"

        # Check scope policy
        allowed, reason = self.scope_policy.check_navigation(url)
        if not allowed:
            return False, reason

        # Check exclude patterns (already done in scope policy, but double-check)
        for pattern in self.scope_policy._exclude_patterns:
            if pattern.search(parsed.path):
                return False, "exclude_pattern"

        return True, "allowed"


@dataclass
class Crawler:
    """
    BFS crawler with configurable limits.
    Emits PageRecord for each successfully crawled page.
    """

    scope_config: ScopeConfig
    context: BrowserContext
    scope_policy: ScopePolicy
    stats: CrawlStats = field(default_factory=CrawlStats)
    _queue: deque[tuple[str, int, Optional[str]]] = field(default_factory=deque)  # (url, depth, discovered_from)
    _visited: set[str] = field(default_factory=set)
    _normalizer: Optional[URLNormalizer] = None

    def __post_init__(self) -> None:
        self._normalizer = URLNormalizer(self.scope_config.target_url, self.scope_policy)
        self._queue.append((self.scope_config.target_url, 0, None))
        self._visited.add(self.scope_config.target_url)

    async def run(self) -> AsyncIterator[PageRecord]:
        """
        Run the crawler, yielding PageRecord for each page.
        Respects max_pages, max_depth, max_wall_seconds, and min_request_interval.
        """
        last_request_time = 0.0

        while self._queue:
            # Check limits
            if self.stats.pages_crawled >= self.scope_config.max_pages:
                logger.info("Max pages reached: %d", self.scope_config.max_pages)
                break

            if self.stats.elapsed_seconds >= self.scope_config.max_wall_seconds:
                logger.info("Max wall time reached: %ds", self.scope_config.max_wall_seconds)
                break

            # Rate limiting
            min_interval = self.scope_config.min_request_interval_ms / 1000.0
            elapsed = time.time() - last_request_time
            if elapsed < min_interval:
                await asyncio.sleep(min_interval - elapsed)

            current_url, depth, discovered_from = self._queue.popleft()

            if depth > self.scope_config.max_depth:
                logger.debug("Skipping %s: depth %d > max %d", current_url, depth, self.scope_config.max_depth)
                continue

            # Crawl the page
            page_record = await self._crawl_page(current_url, depth, discovered_from)
            last_request_time = time.time()

            if page_record:
                self.stats.pages_crawled += 1
                self.stats.total_load_ms += page_record.load_ms or 0
                yield page_record

                # Enqueue links from this page (if not at max depth)
                if depth < self.scope_config.max_depth:
                    await self._enqueue_links(page_record, depth + 1)

        logger.info(
            "Crawl complete: %d pages crawled, %d failed, %.1fs elapsed",
            self.stats.pages_crawled,
            self.stats.pages_failed,
            self.stats.elapsed_seconds,
        )

    async def _crawl_page(
        self, url: str, depth: int, discovered_from: Optional[str]
    ) -> Optional[PageRecord]:
        """Crawl a single page and return PageRecord."""
        page = await self.context.new_page()
        page_id = f"p{self.stats.pages_crawled + 1}"
        start_time = time.time()

        try:
            # Navigate with timeout
            response: Optional[Response] = await page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=15000,
            )

            # Brief settle time for SPAs
            await asyncio.sleep(0.5)

            final_url = page.url
            load_ms = int((time.time() - start_time) * 1000)
            status_code = response.status if response else None
            title = await page.title()

            # Check for redirect off-scope
            allowed, reason = self.scope_policy.check_redirect_chain(url, final_url)
            if not allowed:
                logger.warning("Redirect off-scope: %s -> %s (%s)", url, final_url, reason)
                self.stats.pages_failed += 1
                await page.close()
                return PageRecord(
                    page_id=page_id,
                    session_id="",  # filled by caller
                    url=url,
                    final_url=final_url,
                    depth=depth,
                    discovered_from=discovered_from,
                    status_code=status_code,
                    title=title,
                    load_ms=load_ms,
                    screenshot_evidence_id=None,
                    error=f"Redirect blocked: {reason}",
                    links=[],
                )

            # Extract links before closing page (avoids redundant navigation)
            hrefs = []
            if depth < self.scope_config.max_depth:
                try:
                    await asyncio.sleep(0.3)
                    hrefs = await page.evaluate(
                        """() => Array.from(document.querySelectorAll('a[href]'))
                            .map(a => a.href)
                            .filter(h => h && !h.startsWith('javascript:'))"""
                    )
                except Exception as e:
                    logger.debug("Failed to extract links from %s: %s", url, e)

            await page.close()

            return PageRecord(
                page_id=page_id,
                session_id="",  # filled by caller
                url=url,
                final_url=final_url,
                depth=depth,
                discovered_from=discovered_from,
                status_code=status_code,
                title=title,
                load_ms=load_ms,
                screenshot_evidence_id=None,
                error=None,
                links=hrefs,
            )

        except Exception as e:
            self.stats.pages_failed += 1
            load_ms = int((time.time() - start_time) * 1000)
            logger.error("Failed to crawl %s: %s", url, e)
            return PageRecord(
                page_id=page_id,
                session_id="",
                url=url,
                final_url=url,
                depth=depth,
                discovered_from=discovered_from,
                status_code=None,
                title="",
                load_ms=load_ms,
                screenshot_evidence_id=None,
                error=str(e),
                links=[],
            )

    async def _enqueue_links(
        self, page_record: PageRecord, next_depth: int
    ) -> None:
        """Enqueue links already extracted during crawl."""
        for href in page_record.links:
            normalized = self._normalizer.normalize(href)
            allowed, reason = self._normalizer.is_crawlable(normalized, self._visited)

            if not allowed:
                if reason == "already_visited":
                    self.stats.urls_skipped_visited += 1
                elif "blocked_offscope" in reason or "offscope" in reason:
                    self.stats.urls_skipped_offscope += 1
                elif reason == "exclude_pattern":
                    self.stats.urls_skipped_exclude += 1
                elif reason == "static_file":
                    self.stats.urls_skipped_static += 1
                continue

            self._visited.add(normalized)
            self._queue.append((normalized, next_depth, page_record.final_url))
            self.stats.urls_enqueued += 1