"""DOM observation — builds structured Observation with BugHunter-minted element IDs."""

from __future__ import annotations

import logging
from typing import Optional

from playwright.async_api import Page

from bughunter.models import (
    ElementSnapshot,
    FormFieldSnapshot,
    FormSnapshot,
    Observation,
)

logger = logging.getLogger(__name__)

# JavaScript to extract a structured DOM snapshot
_DOM_EXTRACT_JS = """
() => {
    const safeText = (el) => (el ? el.textContent.trim().substring(0, 200) : '');
    const safeAttr = (el, attr) => (el ? (el.getAttribute(attr) || '') : '');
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

    // Interactive elements for LLM observation
    const interactiveSelectors = 'a[href], button, input, select, textarea, [role="button"], [role="link"], [role="tab"], [role="menuitem"], [role="checkbox"], [role="radio"], [role="combobox"], summary';
    const elements = Array.from(document.querySelectorAll(interactiveSelectors));
    
    return elements.map((el, idx) => {
        const rect = el.getBoundingClientRect();
        const style = window.getComputedStyle(el);
        const isVisible = rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
        const isEnabled = !el.disabled && !el.hasAttribute('aria-disabled');
        
        const tagName = el.tagName.toLowerCase();
        let role = el.getAttribute('role');
        let accessibleName = el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || '';
        let text = '';
        let inputType = null;
        let isInput = false;
        
        if (tagName === 'input') {
            inputType = el.type;
            isInput = true;
            text = el.placeholder || el.value || '';
            if (!accessibleName) {
                const label = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
                accessibleName = label ? safeText(label) : (el.getAttribute('placeholder') || el.name || '');
            }
        } else if (tagName === 'select') {
            isInput = true;
            inputType = 'select';
            if (!accessibleName) {
                const label = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
                accessibleName = label ? safeText(label) : (el.name || '');
            }
        } else if (tagName === 'textarea') {
            isInput = true;
            inputType = 'textarea';
            text = el.placeholder || el.value || '';
            if (!accessibleName) {
                const label = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
                accessibleName = label ? safeText(label) : (el.getAttribute('placeholder') || el.name || '');
            }
        } else if (tagName === 'a') {
            accessibleName = accessibleName || safeText(el) || el.getAttribute('href') || '';
        } else if (tagName === 'button') {
            accessibleName = accessibleName || safeText(el) || el.value || '';
        } else if (['summary', 'div', 'span'].includes(tagName)) {
            accessibleName = accessibleName || safeText(el);
        }
        
        return {
            index: idx,
            tag: tagName,
            role: role,
            accessibleName: accessibleName,
            text: text,
            selector: getSelector(el),
            inputType: inputType,
            isVisible: isVisible,
            isEnabled: isEnabled,
            bbox: [Math.round(rect.x), Math.round(rect.y), Math.round(rect.width), Math.round(rect.height)],
        };
    }).filter(e => e.isVisible && e.isEnabled);
}
"""


async def observe(page: Page) -> Observation:
    """
    Build an Observation from the current page.
    Returns structured DOM facts plus a compact element list with BugHunter-minted IDs.
    """
    url = page.url
    title = await page.title()

    # Extract interactive elements
    raw_elements = await page.evaluate(_DOM_EXTRACT_JS)

    elements: list[ElementSnapshot] = []
    for i, raw in enumerate(raw_elements):
        element_id = f"e{i + 1}"
        elements.append(
            ElementSnapshot(
                element_id=element_id,
                tag=raw["tag"],
                role=raw["role"],
                accessible_name=raw["accessibleName"] or None,
                text=raw["text"] or None,
                selector=raw["selector"],
                input_type=raw["inputType"],
                is_visible=raw["isVisible"],
                is_enabled=raw["isEnabled"],
                bbox=tuple(raw["bbox"]) if raw["bbox"] else None,
            )
        )

    # Extract forms with fields
    forms = await _extract_forms(page)

    # Get console/network error counts (will be populated by detectors)
    console_errors_count = 0
    network_errors_count = 0

    return Observation(
        url=url,
        title=title,
        elements=elements,
        forms=forms,
        console_errors_count=console_errors_count,
        network_errors_count=network_errors_count,
    )


async def _extract_forms(page: Page) -> list[FormSnapshot]:
    """Extract form structures with fields."""
    forms_raw = await page.evaluate(
        """() => {
        const forms = Array.from(document.querySelectorAll('form'));
        return forms.map(form => {
            const fields = Array.from(form.querySelectorAll('input, textarea, select')).map(el => {
                const labelEl = el.id ? document.querySelector('label[for="' + el.id + '"]') : null;
                return {
                    selector: el.id ? '#' + el.id : (el.name ? '[name="' + el.name + '"]' : el.tagName.toLowerCase()),
                    name: el.name || '',
                    field_type: el.type || el.tagName.toLowerCase(),
                    label: labelEl ? labelEl.textContent.trim() : '',
                    placeholder: el.placeholder || '',
                    required: el.required || false,
                    autocomplete: el.autocomplete || '',
                };
            });
            return {
                selector: form.id ? '#' + form.id : 'form',
                action: form.action || '',
                method: (form.method || 'get').toLowerCase(),
                fields: fields,
            };
        });
    }"""
    )

    forms: list[FormSnapshot] = []
    for form_raw in forms_raw:
        fields = [
            FormFieldSnapshot(
                selector=f["selector"],
                name=f["name"],
                field_type=f["field_type"],
                label=f["label"] or None,
                placeholder=f["placeholder"] or None,
                required=f["required"],
                autocomplete=f["autocomplete"] or None,
                value_class=None,
            )
            for f in form_raw["fields"]
        ]
        forms.append(
            FormSnapshot(
                selector=form_raw["selector"],
                action=form_raw["action"],
                method=form_raw["method"],
                fields=fields,
            )
        )

    return forms


async def get_page_text_content(page: Page, max_chars: int = 5000) -> str:
    """Get visible text content of the page (truncated)."""
    text = await page.evaluate(
        f"""() => {{
        const walker = document.createTreeWalker(
            document.body,
            NodeFilter.SHOW_TEXT,
            {{ acceptNode: node => node.parentElement.offsetWidth > 0 && node.parentElement.offsetHeight > 0 ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT }},
            false
        );
        let text = '';
        while (walker.nextNode()) {{
            text += walker.currentNode.textContent.trim() + ' ';
            if (text.length > {max_chars}) break;
        }}
        return text.substring(0, {max_chars});
    }}"""
    )
    return text.strip()