"""Console error detector — monitors browser console and page errors."""

from __future__ import annotations

import logging
from typing import Any

from playwright.async_api import Page

from bughunter.models import Finding
from bughunter.utils.ids import deterministic_id

logger = logging.getLogger(__name__)


class ConsoleMonitor:
    """
    Monitors browser console for errors and warnings.
    Attaches to a page and collects findings.
    """

    def __init__(self, page: Page) -> None:
        self.page = page
        self._findings: list[dict[str, Any]] = []
        self._attach_listeners()

    def _attach_listeners(self) -> None:
        """Attach console and pageerror listeners."""

        def on_console(msg) -> None:
            msg_type = msg.type
            if msg_type not in ("error", "warning"):
                return

            text = msg.text
            if self._is_noise(text):
                return

            self._findings.append(
                {
                    "type": msg_type,
                    "message": text,
                    "url": self.page.url,
                    "timestamp": __import__("time").time(),
                }
            )
            logger.debug("Console %s: %s", msg_type, text)

        def on_page_error(error) -> None:
            self._findings.append(
                {
                    "type": "error",
                    "message": error.message,
                    "url": self.page.url,
                    "timestamp": __import__("time").time(),
                    "stack_trace": error.stack,
                }
            )
            logger.debug("Page error: %s", error.message)

        self.page.on("console", on_console)
        self.page.on("pageerror", on_page_error)

    def _is_noise(self, message: str) -> bool:
        """Filter out common noise patterns."""
        noise_patterns = [
            "favicon.ico",
            "chrome-extension",
            "third-party",
            "webpack",
            "hot-update",
            "source map",
            "DevTools",
        ]
        return any(pattern.lower() in message.lower() for pattern in noise_patterns)

    def get_findings(self) -> list[Finding]:
        """Get collected findings as Finding objects and clear buffer."""
        findings = []
        for f in self._findings:
            fingerprint = f"console:{f['type']}:{f['message'][:100]}"
            findings.append(
                Finding(
                    finding_id=deterministic_id("console", fingerprint),
                    fingerprint=fingerprint,
                    session_id="",
                    detector="console",
                    rule_id=f"console_{f['type']}",
                    title=f"Console {f['type'].capitalize()}",
                    description=f["message"][:500],
                    page_url=f["url"],
                    element_locator=None,
                    severity="high" if f["type"] == "error" else "medium",
                    confidence=0.95,
                    status="candidate",  # Will be verified later
                    first_seen=__import__("datetime").datetime.fromtimestamp(f["timestamp"]),
                    last_seen=__import__("datetime").datetime.fromtimestamp(f["timestamp"]),
                )
            )
        self._findings.clear()
        return findings

    def peek_findings(self) -> list[dict[str, Any]]:
        """Get findings without clearing buffer."""
        return self._findings[:]