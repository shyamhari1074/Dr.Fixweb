"""Network error detector — monitors failed HTTP requests."""

from __future__ import annotations

import logging
from typing import Any

from playwright.async_api import Page, Response, Request

from bughunter.models import Finding
from bughunter.utils.ids import deterministic_id

logger = logging.getLogger(__name__)


class NetworkMonitor:
    """
    Monitors network requests for failures (4xx, 5xx, requestfailed).
    Does NOT capture response bodies (privacy).
    """

    def __init__(self, page: Page) -> None:
        self.page = page
        self._findings: list[dict[str, Any]] = []
        self._attach_listeners()

    def _attach_listeners(self) -> None:
        """Attach response and requestfailed listeners."""

        async def on_response(response: Response) -> None:
            status = response.status
            if status < 400:
                return

            url = response.url
            if self._is_noise(url):
                return

            # Do NOT capture response body (privacy/security)
            self._findings.append(
                {
                    "url": url,
                    "method": response.request.method,
                    "status": status,
                    "status_text": response.status_text,
                    "timestamp": __import__("time").time(),
                    "page_url": self.page.url,
                }
            )
            logger.debug("Network error: %d %s %s", status, response.request.method, url)

        def on_request_failed(request: Request) -> None:
            url = request.url
            if self._is_noise(url):
                return

            failure = request.failure
            error_text = failure if isinstance(failure, str) else (failure.error_text if failure else "Request failed")
            self._findings.append(
                {
                    "url": url,
                    "method": request.method,
                    "status": 0,
                    "status_text": error_text,
                    "timestamp": __import__("time").time(),
                    "page_url": self.page.url,
                }
            )
            logger.debug("Request failed: %s %s - %s", request.method, url, error_text)

        self.page.on("response", on_response)
        self.page.on("requestfailed", on_request_failed)

    def _is_noise(self, url: str) -> bool:
        """Filter out common false positives."""
        noise_patterns = [
            "favicon.ico",
            "chrome-extension",
            "analytics",
            "tracking",
            ".woff",
            ".woff2",
            ".map",
        ]
        return any(pattern.lower() in url.lower() for pattern in noise_patterns)

    def get_findings(self) -> list[Finding]:
        """Get collected findings as Finding objects and clear buffer."""
        findings = []
        for f in self._findings:
            # Determine severity by status
            if f["status"] >= 500:
                severity = "high"
            elif f["status"] >= 400:
                severity = "medium"
            else:
                severity = "low"

            fingerprint = f"network:{f['method']}:{f['status']}:{f['url'][:100]}"
            findings.append(
                Finding(
                    finding_id=deterministic_id("network", fingerprint),
                    fingerprint=fingerprint,
                    session_id="",
                    detector="network",
                    rule_id=f"http_{f['status']//100}xx" if f["status"] > 0 else "request_failed",
                    title=f"HTTP {f['status']} {f['method']}" if f["status"] > 0 else f"Request Failed: {f['method']}",
                    description=f"{f['method']} {f['url']} → {f['status']} {f['status_text']}",
                    page_url=f["page_url"],
                    element_locator=None,
                    severity=severity,
                    confidence=0.95,
                    status="candidate",
                    first_seen=__import__("datetime").datetime.fromtimestamp(f["timestamp"]),
                    last_seen=__import__("datetime").datetime.fromtimestamp(f["timestamp"]),
                )
            )
        self._findings.clear()
        return findings

    def peek_findings(self) -> list[dict[str, Any]]:
        """Get findings without clearing buffer."""
        return self._findings[:]