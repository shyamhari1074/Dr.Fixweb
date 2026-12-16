"""Scope and authorization controller — the only authority on what is allowed."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ValidationError

from bughunter.models import ScopeConfig


class ScopePolicy:
    """
    Enforces authorization and scope policies.
    This is the SINGLE authority on whether a URL or request is allowed.
    """

    def __init__(self, config: ScopeConfig) -> None:
        self.config = config
        self._allowed_origins = set(config.allowed_origins)
        self._exclude_patterns = [re.compile(p) for p in config.exclude_path_patterns]

    @classmethod
    def from_file(cls, path: str | Path) -> ScopePolicy:
        """Load scope configuration from a TOML file."""
        import tomllib

        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Scope file not found: {path}")

        with path.open("rb") as f:
            data = tomllib.load(f)

        try:
            config = ScopeConfig(**data)
        except ValidationError as e:
            raise ValueError(f"Invalid scope configuration: {e}") from e

        # Validate required fields
        if not config.authorized_by.strip():
            raise ValueError("Scope config must have non-empty 'authorized_by'")
        if not config.authorization_note.strip():
            raise ValueError("Scope config must have non-empty 'authorization_note'")
        if not config.allowed_origins:
            raise ValueError("Scope config must have at least one 'allowed_origins'")

        # Verify target_url is within allowed_origins
        target_origin = cls._get_origin(config.target_url)
        if target_origin not in config.allowed_origins:
            raise ValueError(
                f"target_url origin '{target_origin}' not in allowed_origins: {config.allowed_origins}"
            )

        return cls(config)

    @staticmethod
    def _get_origin(url: str) -> str:
        """Extract origin (scheme + host + port) from URL."""
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            raise ValueError(f"Invalid URL (missing scheme or host): {url}")
        # Normalize: include port if non-standard
        port = parsed.port
        if port is None:
            port = 443 if parsed.scheme == "https" else 80
        standard_port = (parsed.scheme == "https" and port == 443) or (
            parsed.scheme == "http" and port == 80
        )
        host = parsed.hostname or ""
        if standard_port:
            return f"{parsed.scheme}://{host}"
        return f"{parsed.scheme}://{host}:{port}"

    @staticmethod
    def _normalize_url(url: str, base_url: str) -> str:
        """Resolve relative URLs against base and strip fragment."""
        from urllib.parse import urljoin

        if url.startswith("//"):
            parsed_base = urlparse(base_url)
            url = f"{parsed_base.scheme}:{url}"
        elif not url.startswith(("http://", "https://")):
            url = urljoin(base_url, url)

        parsed = urlparse(url)
        # Strip fragment
        return parsed._replace(fragment="").geturl()

    def check_navigation(self, url: str) -> tuple[bool, str]:
        """
        Check if a navigation (top-level or frame) is allowed.

        Returns:
            (allowed, reason)
        """
        # Check scheme
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            return False, f"blocked_offscope: non-http(s) scheme '{parsed.scheme}'"

        # Check origin
        origin = self._get_origin(url)
        if origin not in self._allowed_origins:
            return False, f"blocked_offscope: origin '{origin}' not in allowed_origins"

        # Check exclude patterns
        for pattern in self._exclude_patterns:
            if pattern.search(parsed.path):
                return False, f"blocked_exclude: path matches exclude pattern"

        return True, "allowed"

    def check_request(
        self, method: str, url: str, resource_type: str
    ) -> tuple[bool, str]:
        """
        Check if a subresource request is allowed (Network Guard).

        Args:
            method: HTTP method
            url: Request URL
            resource_type: Playwright resource type (document, script, image, fetch, etc.)

        Returns:
            (allowed, reason)
        """
        parsed = urlparse(url)

        # Allow data: and blob: URLs
        if parsed.scheme in ("data", "blob"):
            return True, "allowed"

        # Block non-http(s)/ws(s) schemes (javascript:, mailto:, etc.)
        if parsed.scheme not in ("http", "https", "ws", "wss"):
            return False, f"blocked_offscope: non-http(s)/ws(s) scheme '{parsed.scheme}'"

        # Check origin
        origin = self._get_origin(url)
        is_same_origin = origin in self._allowed_origins

        # Top-level navigations (document) must be same-origin
        if resource_type == "document":
            if not is_same_origin:
                return False, f"blocked_offscope: document navigation to '{origin}'"
            return True, "allowed"

        # Non-GET/HEAD/OPTIONS requests are mutations
        if method.upper() not in ("GET", "HEAD", "OPTIONS"):
            if self.config.environment == "production":
                return False, "blocked_mutation: mutating request denied in production"
            if not self.config.allow_mutating_requests:
                return False, "blocked_mutation: mutating request not allowed (allow_mutating_requests=false)"
            if not is_same_origin:
                return False, "blocked_mutation: cross-origin mutating request denied"
            return True, "allowed_mutation"

        # Passive subresources (script, style, image, font, etc.) allowed by default
        # even cross-origin — pages need them to render
        passive_types = {
            "script",
            "stylesheet",
            "image",
            "font",
            "media",
            "manifest",
            "texttrack",
            "xhr",
            "fetch",
            "eventsource",
            "websocket",
            "other",
        }
        if resource_type in passive_types:
            return True, "allowed_subresource"

        # Unknown resource type — deny by default for safety
        return False, f"blocked_unknown: resource_type '{resource_type}' not recognized"

    def check_redirect_chain(
        self, original_url: str, final_url: str
    ) -> tuple[bool, str]:
        """
        Check a redirect chain — all intermediate URLs must be allowed.
        Called after navigation completes.
        """
        # In practice, Playwright gives us the final URL. We check both.
        allowed_orig, reason_orig = self.check_navigation(original_url)
        if not allowed_orig:
            return False, reason_orig

        allowed_final, reason_final = self.check_navigation(final_url)
        if not allowed_final:
            return False, f"blocked_redirect: {reason_final}"

        return True, "allowed"


@dataclass
class ScopeDecision:
    """Result of a scope check."""

    allowed: bool
    reason: str
    category: Literal["navigation", "request", "redirect"]


def validate_scope_file(path: str | Path) -> tuple[bool, str]:
    """
    Validate a scope file without creating a ScopePolicy.
    Returns (valid, error_message).
    """
    try:
        ScopePolicy.from_file(path)
        return True, "valid"
    except (FileNotFoundError, ValueError, OSError) as e:
        return False, str(e)