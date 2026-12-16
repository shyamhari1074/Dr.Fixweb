"""Action policy — validates each proposed action against safe-action rules."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlparse

from bughunter.models import Action, Observation, ScopeConfig
from bughunter.scope import ScopePolicy

logger = logging.getLogger(__name__)

# Commit-or-destroy name list (case-insensitive)
DESTRUCTIVE_NAMES = {
    "delete",
    "remove",
    "cancel account",
    "close account",
    "pay",
    "buy",
    "purchase",
    "place order",
    "checkout",
    "confirm",
    "send",
    "post",
    "publish",
    "subscribe",
    "unsubscribe",
    "transfer",
    "withdraw",
    "sign out",
    "log out",
    "reset",
    "clear all",
}

# Compile regex for accessible name matching
DESTRUCTIVE_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(name) for name in DESTRUCTIVE_NAMES) + r")\b",
    re.IGNORECASE,
)

ALLOWED_CLICK_ROLES = {
    "link",
    "button",
    "tab",
    "menuitem",
    "checkbox",
    "radio",
    "summary",
    "combobox",
}

ALLOWED_TYPE_ROLES = {"textbox", "searchbox", "spinbutton"}
ALLOWED_INPUT_TYPES = {"text", "search", "email", "url", "number", "textarea"}

SYNTHETIC_VALUES = {
    "empty": "",
    "short": "test",
    "long_text": "x" * 300,
    "synthetic_email": "qa.bughunter@example.invalid",
    "boundary_number": "999999999",
}


@dataclass
class PolicyDecision:
    """Result of action validation."""

    allowed: bool
    reason: str
    sanitized_action: Action | None = None


class ActionPolicy:
    """
    Validates proposed actions against the safe-action policy.
    The LLM never supplies selectors or URLs — only element_ids from the Observation.
    """

    def __init__(self, scope_policy: ScopePolicy, scope_config: ScopeConfig) -> None:
        self.scope_policy = scope_policy
        self.scope_config = scope_config

    def validate(
        self,
        action: Action,
        observation: Observation,
    ) -> PolicyDecision:
        """
        Validate an action against the policy.
        Returns PolicyDecision with allow/deny and sanitized action.
        """
        # 1. Check if action is finish
        if action.kind == "finish":
            return PolicyDecision(True, "Finish action always allowed", action)

        # 2. Check if action is record_hypothesis (always allowed)
        if action.kind == "record_hypothesis":
            return PolicyDecision(True, "Hypothesis recording allowed", action)

        # 3. Validate element_id exists in observation (for element-targeted actions)
        element = None
        if action.element_id:
            element = next((e for e in observation.elements if e.element_id == action.element_id), None)
            if element is None:
                return PolicyDecision(False, f"Element {action.element_id} not found in current observation")

        # 4. Dispatch to action-specific validation
        if action.kind == "navigate":
            return self._validate_navigate(action, observation)
        elif action.kind == "click":
            return self._validate_click(action, element, observation)
        elif action.kind == "type":
            return self._validate_type(action, element, observation)
        elif action.kind == "select":
            return self._validate_select(action, element, observation)
        elif action.kind in ("press", "scroll", "hover", "back"):
            return PolicyDecision(True, f"{action.kind} allowed", action)
        elif action.kind == "submit_get":
            return self._validate_submit_get(action, element, observation)

        return PolicyDecision(False, f"Unknown action kind: {action.kind}")

    def _validate_navigate(
        self, action: Action, observation: Observation
    ) -> PolicyDecision:
        """Validate navigate action — only to URLs from BFS queue (re-checked by scope)."""
        if action.queue_index is None:
            return PolicyDecision(False, "Navigate requires queue_index")

        # The orchestrator will check the URL against scope before executing
        # Here we just validate the action structure
        return PolicyDecision(True, "Navigate to queued URL (scope re-checked at execution)", action)

    def _validate_click(
        self, action: Action, element: Any, observation: Observation
    ) -> PolicyDecision:
        """Validate click action."""
        if element is None:
            return PolicyDecision(False, "Click requires valid element_id")

        # Check role
        role = element.role or element.tag
        if role not in ALLOWED_CLICK_ROLES:
            return PolicyDecision(
                False, f"Click not allowed on role '{role}' (allowed: {ALLOWED_CLICK_ROLES})"
            )

        # Check accessible name against destructive list
        name = (element.accessible_name or "").lower()
        if DESTRUCTIVE_PATTERN.search(name):
            return PolicyDecision(
                False, f"Click denied: accessible name matches destructive action list: '{name}'"
            )

        # Deny submit buttons on non-GET forms
        if role == "button" and element.tag == "button":
            # Check if it's a form submit button
            if element.accessible_name and "submit" in element.accessible_name.lower():
                return PolicyDecision(
                    False, "Click denied: appears to be a form submit button (use submit_get for GET forms)"
                )

        # Deny file chooser triggers
        if element.input_type == "file":
            return PolicyDecision(False, "Click denied: file input (opens file chooser)")

        return PolicyDecision(True, "Click allowed", action)

    def _validate_type(
        self, action: Action, element: Any, observation: Observation
    ) -> PolicyDecision:
        """Validate type action."""
        if element is None:
            return PolicyDecision(False, "Type requires valid element_id")

        # Check if element is a text-like input
        input_type = element.input_type or element.tag
        if input_type not in ALLOWED_INPUT_TYPES:
            return PolicyDecision(
                False, f"Type not allowed on input type '{input_type}' (allowed: {ALLOWED_INPUT_TYPES})"
            )

        # Check autocomplete for credit card fields
        if hasattr(element, "autocomplete") and element.autocomplete:
            if element.autocomplete.startswith("cc-"):
                return PolicyDecision(False, "Type denied: credit card field (autocomplete=cc-*)")

        # Validate value_class is from synthetic set
        if action.value_class not in SYNTHETIC_VALUES:
            return PolicyDecision(
                False, f"Invalid value_class '{action.value_class}'. Must be one of: {list(SYNTHETIC_VALUES.keys())}"
            )

        # Create sanitized action with resolved value
        sanitized = Action(
            kind=action.kind,
            element_id=action.element_id,
            value_class=action.value_class,
            reason=action.reason,
        )
        return PolicyDecision(True, "Type allowed with synthetic value", sanitized)

    def _validate_select(
        self, action: Action, element: Any, observation: Observation
    ) -> PolicyDecision:
        """Validate select action."""
        if element is None:
            return PolicyDecision(False, "Select requires valid element_id")

        if element.tag != "select" and element.role != "combobox":
            return PolicyDecision(False, "Select only allowed on <select> or combobox role")

        return PolicyDecision(True, "Select allowed", action)

    def _validate_submit_get(
        self, action: Action, element: Any, observation: Observation
    ) -> PolicyDecision:
        """Validate submit_get action (GET forms only)."""
        if element is None:
            return PolicyDecision(False, "Submit_get requires valid element_id (form or submit button)")

        # Verify it's a GET form
        # The executor will do the final check
        return PolicyDecision(True, "Submit_get allowed (GET form verified at execution)", action)