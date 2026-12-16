"""Network Guard — network-level enforcement via context.route()."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlparse

from playwright.async_api import Route

from bughunter.scope import ScopePolicy

logger = logging.getLogger(__name__)


@dataclass
class BlockedRequest:
    """Record of a blocked request."""

    url: str
    method: str
    resource_type: str
    reason: str
    frame_url: str


class NetworkGuard:
    """
    Network-level scope enforcement.
    Every request passes through here — LLM cannot bypass.
    """

    def __init__(self, scope_policy: ScopePolicy) -> None:
        self.policy = scope_policy
        self.blocked_requests: list[BlockedRequest] = []
        self._counters = {
            "blocked_offscope": 0,
            "blocked_mutation": 0,
            "blocked_exclude": 0,
            "blocked_redirect": 0,
            "blocked_unknown": 0,
            "allowed": 0,
        }

    async def handle_route(self, route: Route) -> None:
        """
        Main entry point — called for every request.
        Decides: continue, abort, or fulfill.
        """
        request = route.request
        url = request.url
        method = request.method
        resource_type = request.resource_type
        frame_url = request.frame.url if request.frame else ""

        # Check policy
        allowed, reason = self.policy.check_request(method, url, resource_type)

        if not allowed:
            self._record_blocked(url, method, resource_type, reason, frame_url)
            logger.debug("Network Guard blocked: %s %s (%s)", method, url, reason)
            await route.abort(self._error_code_for_reason(reason))
            return

        self._counters["allowed"] += 1
        await route.continue_()

    def _record_blocked(
        self, url: str, method: str, resource_type: str, reason: str, frame_url: str
    ) -> None:
        """Record a blocked request for statistics and reporting."""
        self.blocked_requests.append(
            BlockedRequest(
                url=url,
                method=method,
                resource_type=resource_type,
                reason=reason,
                frame_url=frame_url,
            )
        )
        # Increment counter by category
        if reason.startswith("blocked_offscope"):
            self._counters["blocked_offscope"] += 1
        elif reason.startswith("blocked_mutation"):
            self._counters["blocked_mutation"] += 1
        elif reason.startswith("blocked_exclude"):
            self._counters["blocked_exclude"] += 1
        elif reason.startswith("blocked_redirect"):
            self._counters["blocked_redirect"] += 1
        else:
            self._counters["blocked_unknown"] += 1

    def _error_code_for_reason(self, reason: str) -> str:
        """Map block reason to a network error code."""
        if "offscope" in reason:
            return "blockedbyclient"
        if "mutation" in reason:
            return "blockedbyclient"
        if "exclude" in reason:
            return "blockedbyclient"
        return "blockedbyclient"

    def get_counters(self) -> dict[str, int]:
        """Get blocking statistics."""
        return dict(self._counters)

    def get_blocked_requests(self) -> list[BlockedRequest]:
        """Get list of all blocked requests (and clear buffer)."""
        blocked = self.blocked_requests[:]
        self.blocked_requests.clear()
        return blocked

    def check_redirect(self, original_url: str, final_url: str) -> tuple[bool, str]:
        """
        Check a redirect after navigation completes.
        This catches redirects that the initial navigation check missed.
        """
        return self.policy.check_redirect_chain(original_url, final_url)