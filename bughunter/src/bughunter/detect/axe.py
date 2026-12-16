"""Accessibility detector — wraps the axe-core observer."""

from __future__ import annotations

from bughunter.observe.a11y import AccessibilityObserver
from bughunter.models import Finding
from playwright.async_api import Page


async def find_a11y_issues(page: Page) -> list[Finding]:
    """
    Run accessibility audit on the current page.
    Returns list of Finding objects.
    """
    observer = AccessibilityObserver()
    return await observer.audit(page)