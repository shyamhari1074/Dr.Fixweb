"""Safe action executor — executes validated actions through resolved locators."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlparse

from playwright.async_api import Page

from bughunter.models import Action, Observation, ScopeConfig
from bughunter.agent.policy import SYNTHETIC_VALUES

logger = logging.getLogger(__name__)


@dataclass
class ActionResult:
    """Result of executing an action."""

    success: bool
    url_before: str
    url_after: Optional[str] = None
    error: Optional[str] = None


class SafeExecutor:
    """
    Executes validated actions.
    Resolves element_ids to Playwright locators.
    Never executes arbitrary code or unrestricted selectors.
    """

    def __init__(self, scope_config: ScopeConfig) -> None:
        self.scope_config = scope_config

    async def execute(
        self,
        action: Action,
        observation: Observation,
        page: Page,
    ) -> ActionResult:
        """Execute a validated action."""
        url_before = page.url

        try:
            if action.kind == "navigate":
                return await self._execute_navigate(action, observation, page, url_before)
            elif action.kind == "click":
                return await self._execute_click(action, observation, page, url_before)
            elif action.kind == "type":
                return await self._execute_type(action, observation, page, url_before)
            elif action.kind == "select":
                return await self._execute_select(action, observation, page, url_before)
            elif action.kind == "press":
                return await self._execute_press(action, observation, page, url_before)
            elif action.kind == "scroll":
                return await self._execute_scroll(action, page, url_before)
            elif action.kind == "hover":
                return await self._execute_hover(action, observation, page, url_before)
            elif action.kind == "back":
                return await self._execute_back(page, url_before)
            elif action.kind == "submit_get":
                return await self._execute_submit_get(action, observation, page, url_before)
            elif action.kind in ("finish", "record_hypothesis"):
                return ActionResult(success=True, url_before=url_before, url_after=page.url)
            else:
                return ActionResult(
                    success=False, url_before=url_before, error=f"Unknown action: {action.kind}"
                )

        except Exception as e:
            logger.error("Action execution failed: %s", e)
            return ActionResult(success=False, url_before=url_before, error=str(e))

    def _resolve_locator(self, page: Page, element_id: str, observation: Observation):
        """Resolve element_id to a Playwright locator."""
        element = next((e for e in observation.elements if e.element_id == element_id), None)
        if element is None:
            raise ValueError(f"Element {element_id} not found in observation")

        # Prefer role-based locator, fallback to CSS selector
        if element.role:
            return page.get_by_role(element.role, name=element.accessible_name or "").first
        return page.locator(element.selector).first

    async def _execute_navigate(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute navigate — URL comes from orchestrator's queue, not LLM."""
        # The orchestrator provides the target URL via observation or context
        # This is a placeholder — actual URL resolution happens in orchestrator
        target_url = getattr(page, "_next_queue_url", None)
        if not target_url:
            return ActionResult(
                success=False, url_before=url_before, error="No target URL provided for navigate"
            )

        await page.goto(target_url, wait_until="domcontentloaded", timeout=15000)
        await page.wait_for_load_state("networkidle", timeout=10000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_click(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute click on resolved element."""
        locator = self._resolve_locator(page, action.element_id, observation)
        await locator.click(timeout=5000)
        await page.wait_for_load_state("domcontentloaded", timeout=5000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_type(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute type with synthetic value."""
        if action.value_class not in SYNTHETIC_VALUES:
            return ActionResult(
                success=False, url_before=url_before, error=f"Unknown value_class: {action.value_class}"
            )

        value = SYNTHETIC_VALUES[action.value_class]
        locator = self._resolve_locator(page, action.element_id, observation)
        await locator.fill(value, timeout=5000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_select(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute select option."""
        locator = self._resolve_locator(page, action.element_id, observation)
        # For select, we need a value — use first non-empty option
        options = await locator.locator("option").all_text_contents()
        if not options:
            return ActionResult(success=False, url_before=url_before, error="No options in select")

        # Pick first non-empty option
        value = next((opt for opt in options if opt.strip()), options[0])
        await locator.select_option(value, timeout=5000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_press(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute key press (Tab, Escape, Enter)."""
        # Determine focused element or use page-level press
        key = "Tab"  # Default
        if action.value_class:
            key_map = {"tab": "Tab", "escape": "Escape", "enter": "Enter"}
            key = key_map.get(action.value_class.lower(), "Tab")

        await page.keyboard.press(key)
        await page.wait_for_load_state("domcontentloaded", timeout=2000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_scroll(
        self, action: Action, page: Page, url_before: str
    ) -> ActionResult:
        """Execute scroll."""
        await page.evaluate("window.scrollBy(0, 500)")
        await page.wait_for_timeout(300)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_hover(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute hover."""
        locator = self._resolve_locator(page, action.element_id, observation)
        await locator.hover(timeout=5000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_back(self, page: Page, url_before: str) -> ActionResult:
        """Execute browser back."""
        await page.go_back(timeout=5000)
        await page.wait_for_load_state("domcontentloaded", timeout=5000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)

    async def _execute_submit_get(
        self, action: Action, observation: Observation, page: Page, url_before: str
    ) -> ActionResult:
        """Execute GET form submission."""
        locator = self._resolve_locator(page, action.element_id, observation)

        # Verify it's a GET form
        form = locator.locator("xpath=ancestor::form").first
        method = await form.get_attribute("method")
        if method and method.lower() != "get":
            return ActionResult(
                success=False, url_before=url_before, error="Form is not GET method"
            )

        # Check for password/payment/file fields
        has_sensitive = await form.locator(
            'input[type="password"], input[autocomplete^="cc-"], input[type="file"]'
        ).count()
        if has_sensitive > 0:
            return ActionResult(
                success=False, url_before=url_before, error="Form contains sensitive fields"
            )

        await locator.click(timeout=5000)
        await page.wait_for_load_state("networkidle", timeout=10000)
        return ActionResult(success=True, url_before=url_before, url_after=page.url)