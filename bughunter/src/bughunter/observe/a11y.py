"""Accessibility observer — runs vendored axe-core in the open page."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from playwright.async_api import Page

from bughunter.models import Finding
from bughunter.utils.ids import deterministic_id

logger = logging.getLogger(__name__)

# Path to vendored axe-core (will be downloaded during setup)
AXE_CORE_PATH = Path(__file__).parent.parent.parent.parent / "third_party" / "axe.min.js"


class AccessibilityObserver:
    """Runs axe-core accessibility audit in the current page."""

    def __init__(self) -> None:
        self._axe_injected = False

    async def _ensure_axe(self, page: Page) -> bool:
        """Inject axe-core if not already injected."""
        if self._axe_injected:
            return True

        if not AXE_CORE_PATH.exists():
            logger.warning("axe-core not found at %s, skipping accessibility audit", AXE_CORE_PATH)
            return False

        try:
            await page.add_script_tag(path=str(AXE_CORE_PATH))
            await page.wait_for_function("typeof axe !== 'undefined'", timeout=10000)
            self._axe_injected = True
            return True
        except Exception as e:
            logger.warning("Failed to inject axe-core: %s", e)
            return False

    async def audit(self, page: Page) -> list[Finding]:
        """
        Run axe-core audit on the current page.
        Returns list of Finding objects for accessibility violations.
        """
        if not await self._ensure_axe(page):
            return []

        try:
            raw_results = await page.evaluate(
                """() => axe.run().then(r => ({
                    violations: r.violations,
                    passes: r.passes.length,
                    incomplete: r.incomplete.length
                }))"""
            )

            violations = raw_results.get("violations", [])
            findings: list[Finding] = []

            for violation in violations:
                # Map axe impact to our severity
                impact_map = {
                    "critical": "critical",
                    "serious": "high",
                    "moderate": "medium",
                    "minor": "low",
                }
                severity = impact_map.get(violation.get("impact", "minor"), "low")

                # Build description from violation
                nodes = violation.get("nodes", [])
                selectors = [n.get("target", [""])[0] for n in nodes[:3] if n.get("target")]
                selector_str = ", ".join(selectors) if selectors else ""

                fingerprint = f"a11y:{violation.get('id', 'unknown')}:{selector_str}"
                finding = Finding(
                    finding_id=deterministic_id("a11y", fingerprint),
                    fingerprint=fingerprint,
                    session_id="",  # filled by caller
                    detector="a11y",
                    rule_id=f"axe:{violation.get('id', 'unknown')}",
                    title=f"Accessibility: {violation.get('help', 'Violation')}",
                    description=f"{violation.get('description', '')} (Impact: {violation.get('impact', 'unknown')})",
                    page_url=page.url,
                    element_locator=selector_str or None,
                    severity=severity,
                    confidence=0.9,  # axe-core is deterministic
                    status="confirmed",  # axe violations are deterministic
                    first_seen=__import__("datetime").datetime.now(),
                    last_seen=__import__("datetime").datetime.now(),
                )
                findings.append(finding)

            logger.info("axe-core audit on %s: %d violations", page.url, len(findings))
            return findings

        except Exception as e:
            logger.warning("axe-core audit failed for %s: %s", page.url, e)
            return []


async def run_axe(page: Page) -> list[Finding]:
    """Standalone function to run axe and return Finding objects."""
    observer = AccessibilityObserver()
    return await observer.audit(page)