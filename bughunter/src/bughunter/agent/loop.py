"""Exploration agent — Observe–Think–Act loop with safety guards."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from pydantic import BaseModel

from bughunter.models import Action, Observation, ScopeConfig
from bughunter.agent.policy import ActionPolicy
from bughunter.agent.executor import SafeExecutor, ActionResult
from bughunter.llm.client import LLMClient
from bughunter.scope import ScopePolicy

logger = logging.getLogger(__name__)


class ActionSchema(BaseModel):
    """Schema for LLM action response."""

    action: str
    element_id: str | None = None
    queue_index: int | None = None
    value_class: str | None = None
    reason: str


@dataclass
class StepResult:
    """Result of one exploration step."""

    action: Action
    action_result: ActionResult
    policy_decision: Any
    new_findings: list[Any] = field(default_factory=list)
    completed: bool = False


class ExplorationAgent:
    """
    Observe–Think–Act exploration agent.
    - Observes page state (DOM, accessibility)
    - Thinks via LLM (with timeout, retry, fallback)
    - Acts via SafeExecutor (validated by ActionPolicy)
    - Checkpoints state for resume
    """

    def __init__(
        self,
        scope_config: ScopeConfig,
        scope_policy: ScopePolicy,
        llm_client: LLMClient,
        page: Any,  # Playwright Page
        session_store: Any,  # Store for checkpointing
        session_id: str,
        max_steps: int = 80,
    ) -> None:
        self.scope_config = scope_config
        self.scope_policy = scope_policy
        self.llm_client = llm_client
        self.page = page
        self.session_store = session_store
        self.session_id = session_id
        self.max_steps = max_steps

        self.action_policy = ActionPolicy(scope_policy, scope_config)
        self.executor = SafeExecutor(scope_config)

        self.step_count = 0
        self.history: list[dict[str, Any]] = []
        self.todo_queue: list[str] = []
        self.consecutive_no_finding_steps = 0
        self.last_action_key: str | None = None
        self.repeat_count = 0

        # Console and network monitors (attached by orchestrator)
        self.console_monitor: Any = None
        self.network_monitor: Any = None

    async def step(self, observation: Observation) -> StepResult:
        """Execute one step of the exploration loop."""
        self.step_count += 1
        logger.info("Exploration step %d/%d", self.step_count, self.max_steps)

        # 1. Check termination conditions
        if self.step_count > self.max_steps:
            logger.info("Max steps reached")
            return StepResult(
                action=Action(kind="finish", reason="Max steps reached"),
                action_result=ActionResult(success=True, url_before=self.page.url),
                policy_decision=None,
                completed=True,
            )

        if self.consecutive_no_finding_steps >= 10:
            logger.info("Stagnation: 10 steps with no new findings")
            return StepResult(
                action=Action(kind="finish", reason="Stagnation detected"),
                action_result=ActionResult(success=True, url_before=self.page.url),
                policy_decision=None,
                completed=True,
            )

        if not self.todo_queue and len(self.history) > 0:
            # No more queued URLs and we've done some exploration
            logger.info("Queue empty, finishing exploration")
            return StepResult(
                action=Action(kind="finish", reason="Queue empty"),
                action_result=ActionResult(success=True, url_before=self.page.url),
                policy_decision=None,
                completed=True,
            )

        # 2. Build prompt for LLM
        prompt = self._build_prompt(observation)

        # 3. Call LLM (Think)
        llm_response, model_id = await self._call_llm(prompt)

        # 4. Parse and validate action
        try:
            action = Action(
                kind=llm_response.action,
                element_id=llm_response.element_id,
                queue_index=llm_response.queue_index,
                value_class=llm_response.value_class,
                reason=llm_response.reason,
            )
        except Exception as e:
            logger.error("Invalid action from LLM: %s", e)
            return await self._handle_invalid_action(observation)

        # 5. Validate action against policy
        policy_decision = self.action_policy.validate(action, observation)

        if not policy_decision.allowed:
            logger.info("Action denied by policy: %s", policy_decision.reason)
            # Feed denial reason back to LLM once
            return await self._handle_denied_action(action, policy_decision, observation)

        # 6. Execute action (Act)
        sanitized_action = policy_decision.sanitized_action or action
        action_result = await self.executor.execute(sanitized_action, observation, self.page)

        # 7. Record step in history
        action_key = f"{action.kind}:{action.element_id or action.queue_index or ''}"
        if action_key == self.last_action_key:
            self.repeat_count += 1
        else:
            self.repeat_count = 1
            self.last_action_key = action_key

        self.history.append(
            {
                "step": self.step_count,
                "action": action.kind,
                "element_id": action.element_id,
                "reason": action.reason,
                "policy": "allowed" if policy_decision.allowed else "denied",
                "policy_reason": policy_decision.reason,
                "result": "ok" if action_result.success else "error",
                "url": self.page.url,
            }
        )

        # Keep only last 10 history entries
        if len(self.history) > 10:
            self.history = self.history[-10:]

        # 8. Checkpoint
        await self._checkpoint()

        # 9. Collect findings from detectors (handled by orchestrator)
        new_findings = []

        return StepResult(
            action=sanitized_action,
            action_result=action_result,
            policy_decision=policy_decision,
            new_findings=new_findings,
            completed=sanitized_action.kind == "finish",
        )

    def _build_prompt(self, observation: Observation) -> list[dict[str, str]]:
        """Build the LLM prompt with observation and history."""
        system_prompt = f"""You are an autonomous QA exploration agent. Your goal is to explore the web application and find bugs.

TARGET: {self.scope_config.target_url}
ENVIRONMENT: {self.scope_config.environment}

RULES:
1. You are given a list of visible interactive elements with IDs (e1, e2, ...). You MUST use these IDs.
2. You are given a queue of URLs to visit. Use 'navigate' with queue_index to visit them.
3. NEVER supply your own selectors, URLs, or values. Only use element_ids from the observation.
4. Available actions: navigate, click, type, select, press, scroll, hover, back, submit_get, record_hypothesis, finish
5. For 'type', you must specify a value_class: empty, short, long_text, synthetic_email, boundary_number
6. For 'navigate', specify queue_index (0 = first in queue)
7. Call 'finish' when: queue is empty, you're stuck, or you've thoroughly tested major flows

SAFETY:
- NEVER click elements with names like: delete, remove, cancel account, pay, buy, purchase, checkout, confirm, send, post, publish
- NEVER type real credentials — only synthetic values
- NEVER submit POST forms in production
- The system will validate every action before execution

RECENT HISTORY:
{json.dumps(self.history[-3:], indent=2) if self.history else "None"}

CURRENT PAGE:
URL: {observation.url}
Title: {observation.title}

VISIBLE ELEMENTS:
{self._format_elements(observation.elements)}

FORMS:
{self._format_forms(observation.forms)}

QUEUE ({len(self.todo_queue)} items):
{json.dumps(self.todo_queue[:10], indent=2)}"""

        user_prompt = "What is your next action? Return JSON with: action, element_id, queue_index, value_class, reason"

        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def _format_elements(self, elements: list[Any]) -> str:
        """Format elements for LLM prompt."""
        lines = []
        for e in elements[:60]:  # Cap at 60 elements
            name = e.accessible_name or e.text or e.tag
            lines.append(f"  {e.element_id}: [{e.tag}] {name[:80]} (role={e.role}, type={e.input_type})")
        return "\n".join(lines) if lines else "  (none)"

    def _format_forms(self, forms: list[Any]) -> str:
        """Format forms for LLM prompt."""
        lines = []
        for f in forms:
            lines.append(f"  Form {f.selector} ({f.method.upper()}) -> {f.action or 'current'}")
            for field in f.fields:
                lines.append(f"    Field {field.selector}: {field.field_type} '{field.name}' required={field.required}")
        return "\n".join(lines) if lines else "  (none)"

    async def _call_llm(self, prompt: list[dict[str, str]]) -> tuple[ActionSchema, str]:
        """Call LLM with timeout and fallback."""
        try:
            result, model_id = await asyncio.wait_for(
                self.llm_client.complete_json("planner", prompt, ActionSchema),
                timeout=30.0,
            )
            return result, model_id
        except asyncio.TimeoutError:
            logger.warning("LLM call timed out")
            # Return default finish action
            return ActionSchema(action="finish", reason="LLM timeout"), "timeout"
        except Exception as e:
            logger.error("LLM call failed: %s", e)
            return ActionSchema(action="finish", reason=f"LLM error: {e}"), "error"

    async def _handle_invalid_action(self, observation: Observation) -> StepResult:
        """Handle invalid action from LLM."""
        return StepResult(
            action=Action(kind="finish", reason="Invalid LLM action"),
            action_result=ActionResult(success=False, url_before=self.page.url, error="Invalid LLM action"),
            policy_decision=None,
        )

    async def _handle_denied_action(
        self, action: Action, decision: Any, observation: Observation
    ) -> StepResult:
        """Handle denied action — feed reason back once, then try different action."""
        # For now, just finish. A more sophisticated version would re-prompt.
        return StepResult(
            action=Action(kind="finish", reason=f"Action denied: {decision.reason}"),
            action_result=ActionResult(success=True, url_before=self.page.url),
            policy_decision=decision,
            completed=True,
        )

    async def _checkpoint(self) -> None:
        """Save agent state for resume."""
        if self.session_store:
            await self.session_store.save_agent_state(
                self.session_id,
                {
                    "step_count": self.step_count,
                    "history": self.history,
                    "todo_queue": self.todo_queue,
                    "url": self.page.url,
                },
            )

    def add_to_queue(self, urls: list[str]) -> None:
        """Add URLs to the exploration queue."""
        for url in urls:
            if url not in self.todo_queue:
                self.todo_queue.append(url)

    def pop_queue(self) -> Optional[str]:
        """Get next URL from queue."""
        if self.todo_queue:
            return self.todo_queue.pop(0)
        return None

    def record_finding(self) -> None:
        """Reset stagnation counter when a finding is recorded."""
        self.consecutive_no_finding_steps = 0

    def record_no_finding(self) -> None:
        """Increment stagnation counter."""
        self.consecutive_no_finding_steps += 1