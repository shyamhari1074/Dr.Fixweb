"""Broken image detector — finds missing src, 404s, and zero-dimension images."""

from __future__ import annotations

import logging
from typing import Any

from playwright.async_api import Page

from bughunter.models import Finding
from bughunter.utils.ids import deterministic_id

logger = logging.getLogger(__name__)

# In-page JavaScript to detect broken images
_FIND_BROKEN_IMAGES_JS = """
() => {
    const getSelector = (el) => {
        if (el.id) return '#' + el.id;
        let path = el.tagName.toLowerCase();
        if (el.className && typeof el.className === 'string') {
            const classes = el.className.split(/\\s+/).filter(c => c.length > 0);
            if (classes.length > 0) path += '.' + classes.join('.');
        }
        const parent = el.parentElement;
        if (parent) {
            const siblings = Array.from(parent.children).filter(c => c.tagName === el.tagName);
            if (siblings.length > 1) {
                const index = siblings.indexOf(el) + 1;
                path += ':nth-of-type(' + index + ')';
            }
            let parentPath = parent.tagName.toLowerCase();
            if (parent.id) parentPath = '#' + parent.id;
            else if (parent.className && typeof parent.className === 'string') {
                const classes = parent.className.split(/\\s+/).filter(c => c.length > 0);
                if (classes.length > 0) parentPath += '.' + classes.join('.');
            }
            path = parentPath + ' > ' + path;
        }
        return path;
    };

    const images = Array.from(document.querySelectorAll('img'));
    const broken = [];

    for (const img of images) {
        const rect = img.getBoundingClientRect();
        const currentSrc = img.getAttribute('src') || '';
        const currentSrcset = img.getAttribute('srcset') || '';

        const result = {
            src: currentSrc,
            srcset: currentSrcset,
            alt: img.alt || '',
            selector: getSelector(img),
            location: { x: rect.x, y: rect.y },
            reason: '',
        };

        if (!result.src && !result.srcset) {
            result.reason = "Missing both 'src' and 'srcset' attributes";
            broken.push(result);
            continue;
        }

        if (img.complete && (img.naturalWidth === 0 && img.naturalHeight === 0)) {
            result.reason = "Image loaded with 0x0 dimensions (failed to decode or 404)";
            broken.push(result);
        }
    }

    return broken;
}
"""


async def find_broken_images(page: Page) -> list[Finding]:
    """
    Scan the current page for broken images.
    Returns list of Finding objects.
    """
    logger.debug("Scanning page for broken images: %s", page.url)

    try:
        findings_raw = await page.evaluate(_FIND_BROKEN_IMAGES_JS)

        findings: list[Finding] = []
        for raw in findings_raw:
            fingerprint = f"image:{raw['reason']}:{raw['src'][:100]}"
            findings.append(
                Finding(
                    finding_id=deterministic_id("image", fingerprint),
                    fingerprint=fingerprint,
                    session_id="",
                    detector="image",
                    rule_id="missing_src" if "Missing" in raw["reason"] else "zero_dimensions",
                    title="Broken Image",
                    description=f"Broken image: {raw['src'] or raw['srcset']} (Reason: {raw['reason']})",
                    page_url=page.url,
                    element_locator=raw["selector"],
                    severity="medium",
                    confidence=0.95,
                    status="candidate",
                    first_seen=__import__("datetime").datetime.now(),
                    last_seen=__import__("datetime").datetime.now(),
                )
            )

        if findings:
            logger.info("Found %d broken images on %s", len(findings), page.url)
        else:
            logger.debug("No broken images found on %s", page.url)

        return findings

    except Exception as e:
        logger.warning("Broken image scan failed for %s: %s", page.url, e)
        return []