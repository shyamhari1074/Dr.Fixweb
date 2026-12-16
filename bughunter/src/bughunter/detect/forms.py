"""Form validation detector — finds visible validation errors and HTML5 validity issues."""

from __future__ import annotations

import logging
from typing import Any

from playwright.async_api import Page

from bughunter.models import Finding
from bughunter.utils.ids import deterministic_id

logger = logging.getLogger(__name__)

# In-page JavaScript to detect validation errors
_FIND_VALIDATION_ERRORS_JS = """
() => {
    const getSelector = (el) => {
        if (el.id) return '#' + el.id;
        let path = el.tagName.toLowerCase();
        if (el.className && typeof el.className === 'string') {
            const classes = el.className.split(/\\s+/).filter(c => c.length > 0);
            if (classes.length > 0) path += '.' + classes.join('.');
        }
        return path;
    };

    const errors = [];
    const seen = new Map();

    // Common selectors for error messages
    const errorSelectors = [
        '[role="alert"]',
        '.error',
        '.alert-danger',
        '.alert-error',
        '.validation-error',
        '.field-error',
        '.form-error',
        '.error-message',
        '.invalid-feedback',
        '[aria-invalid="true"]',
        '.text-danger',
        '.text-red-500',
        '.text-red-600',
    ];

    // Check each selector for visible error messages
    for (const selector of errorSelectors) {
        const elements = document.querySelectorAll(selector);
        for (const el of elements) {
            const rect = el.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) continue;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden') continue;

            const text = el.textContent?.trim() || '';
            if (!text) continue;
            if (text.length > 200) continue;

            const key = text + '|' + Math.round(rect.x) + '|' + Math.round(rect.y);
            if (seen.has(key)) continue;
            seen.set(key, true);

            errors.push({
                message: text,
                selector: getSelector(el),
                location: { x: rect.x, y: rect.y },
                type: 'visible_error',
            });
        }
    }

    // Check for inputs with aria-invalid
    const invalidInputs = document.querySelectorAll(
        'input[aria-invalid="true"], textarea[aria-invalid="true"], select[aria-invalid="true"]'
    );
    for (const input of invalidInputs) {
        const rect = input.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) continue;

        const ariaDescribedBy = input.getAttribute('aria-describedby');
        let errorMessage = '';

        if (ariaDescribedBy) {
            const errorEl = document.getElementById(ariaDescribedBy);
            if (errorEl) errorMessage = errorEl.textContent?.trim() || '';
        }

        if (!errorMessage) {
            const parent = input.parentElement;
            if (parent) {
                const nearbyError = parent.querySelector('.error, .invalid-feedback, .field-error');
                if (nearbyError) errorMessage = nearbyError.textContent?.trim() || '';
            }
        }

        if (errorMessage) {
            const key = errorMessage + '|' + Math.round(rect.x) + '|' + Math.round(rect.y);
            if (!seen.has(key)) {
                seen.set(key, true);
                errors.push({
                    message: 'Invalid input: ' + errorMessage,
                    selector: getSelector(input),
                    location: { x: rect.x, y: rect.y },
                    type: 'aria_invalid',
                });
            }
        }
    }

    // HTML5 constraint validation - checkValidity() on forms
    const forms = document.querySelectorAll('form');
    for (const form of forms) {
        const invalidFields = form.querySelectorAll('input:invalid, select:invalid, textarea:invalid');
        for (const field of invalidFields) {
            if (field.willValidate && !field.checkValidity()) {
                const rect = field.getBoundingClientRect();
                if (rect.width === 0 || rect.height === 0) continue;

                const key = 'html5:' + field.validationMessage + '|' + Math.round(rect.x) + '|' + Math.round(rect.y);
                if (!seen.has(key)) {
                    seen.set(key, true);
                    errors.push({
                        message: 'HTML5 validation: ' + field.validationMessage,
                        selector: getSelector(field),
                        location: { x: rect.x, y: rect.y },
                        type: 'html5_invalid',
                    });
                }
            }
        }
    }

    return errors;
}
"""


async def find_validation_errors(page: Page) -> list[Finding]:
    """
    Scan the current page for validation errors.
    Returns list of Finding objects.
    """
    logger.debug("Scanning page for validation errors: %s", page.url)

    try:
        findings_raw = await page.evaluate(_FIND_VALIDATION_ERRORS_JS)

        findings: list[Finding] = []
        for raw in findings_raw:
            # Higher confidence for HTML5 checkValidity() (deterministic)
            if raw["type"] == "html5_invalid":
                confidence = 0.95
                severity = "medium"
                rule_id = "html5_validation"
            elif raw["type"] == "aria_invalid":
                confidence = 0.85
                severity = "medium"
                rule_id = "aria_invalid"
            else:
                confidence = 0.7  # Heuristic CSS selectors
                severity = "low"
                rule_id = "visible_error"

            fingerprint = f"form:{raw['type']}:{raw['message'][:100]}"
            findings.append(
                Finding(
                    finding_id=deterministic_id("form", fingerprint),
                    fingerprint=fingerprint,
                    session_id="",
                    detector="form",
                    rule_id=rule_id,
                    title="Form Validation Error",
                    description=raw["message"][:500],
                    page_url=page.url,
                    element_locator=raw["selector"],
                    severity=severity,
                    confidence=confidence,
                    status="candidate",
                    first_seen=__import__("datetime").datetime.now(),
                    last_seen=__import__("datetime").datetime.now(),
                )
            )

        if findings:
            logger.info("Found %d validation errors on %s", len(findings), page.url)
        else:
            logger.debug("No validation errors found on %s", page.url)

        return findings

    except Exception as e:
        logger.warning("Validation error scan failed for %s: %s", page.url, e)
        return []