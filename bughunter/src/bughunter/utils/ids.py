"""Deterministic ID utilities — stable identifiers across runs."""

from __future__ import annotations

import hashlib


def deterministic_id(prefix: str, fingerprint: str, length: int = 8) -> str:
    """
    Generate a deterministic ID from a fingerprint.

    Args:
        prefix: Short prefix like 'image', 'form', 'console', 'network', 'a11y'
        fingerprint: The stable fingerprint string (detector:rule:target)
        length: Number of hex chars from hash (default 8 = 32 bits)

    Returns:
        Stable ID like 'image-a1b2c3d4'
    """
    # Use SHA256 for deterministic hashing (not Python's randomized hash())
    hash_hex = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()[:length]
    return f"{prefix}-{hash_hex}"


def finding_id_from_finding(finding_id_prefix: str, fingerprint: str) -> str:
    """Generate finding_id from a Finding's fingerprint field."""
    return deterministic_id(finding_id_prefix, fingerprint)