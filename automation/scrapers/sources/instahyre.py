"""
Instahyre Job Scraper (BE-70).

Scrapes publicly accessible fresher and entry-level job listings from Instahyre,
normalizing experience, salary, and location fields using the shared scraper
normalizer without bypassing authentication, CAPTCHAs, or access controls.
"""

from html.parser import HTMLParser
import logging
import re
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin

import httpx

from automation.scrapers.base import (
    AccessDeniedError,
    BaseScraper,
    NetworkTimeoutError,
    RateLimitedError,
    ScraperException,
    SelectorNotFoundError,
)
from automation.scrapers.normalizer import (
    normalize_experience,
    normalize_location,
    normalize_salary,
)

logger = logging.getLogger(__name__)

SOURCE_NAME = "instahyre"
DEFAULT_BASE_URL = "https://www.instahyre.com/search-jobs/"
DEFAULT_TIMEOUT_SECONDS = 15.0

_VOID_TAGS = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_CARD_CLASSES = frozenset({"employer-block", "job-card", "job-listing"})
_EMPTY_STATE_CLASSES = frozenset({"no-jobs", "no-results", "empty-state", "jobs-empty"})
_CARD_CONTAINER_TAGS = frozenset({"div", "article", "li"})

_FIELD_CLASS_MAP = {
    "organization_name": frozenset({"company-name", "employer-name"}),
    "title": frozenset({"job-title", "role-title"}),
    "description": frozenset({"job-description", "skills-container", "description"}),
    "experience": frozenset({"experience", "job-experience"}),
    "salary": frozenset({"salary", "job-salary", "ctc"}),
    "location": frozenset({"location", "job-locations", "job-location"}),
}

_REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def _clean_text(value: Optional[str]) -> Optional[str]:
    """Collapses internal whitespace and strips edges; returns None if empty."""
    if not value:
        return None
    collapsed = re.sub(r"\s+", " ", value).strip()
    return collapsed or None


def _match_field(classes: set, data_field: Optional[str]) -> Optional[str]:
    """Maps an element's CSS classes or data-field attribute to a logical card field."""
    if data_field in _FIELD_CLASS_MAP or data_field == "organization_name":
        return data_field
    if data_field == "company":
        return "organization_name"
    for field_name, class_set in _FIELD_CLASS_MAP.items():
        if classes & class_set:
            return field_name
    return None


class _InstahyreHTMLParser(HTMLParser):
    """Lightweight stdlib HTML parser for Instahyre public job cards."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.cards: List[Dict[str, Optional[str]]] = []
        self.has_empty_state = False
        self._in_card = False
        self._card_depth = 0
        self._current_card: Dict[str, Optional[str]] = {}
        self._field_stack: List[Tuple[str, int]] = []
        self._field_buffers: Dict[str, List[str]] = {}
        self._anchor_depth = 0
        self._anchor_href: Optional[str] = None
        self._anchor_text: List[str] = []

    def _start_card(self) -> None:
        self._in_card = True
        self._card_depth = 1
        self._current_card = {
            "organization_name": None,
            "title": None,
            "description": None,
            "experience": None,
            "salary": None,
            "location": None,
            "source_url": None,
        }
        self._field_stack = []
        self._field_buffers = {}
        self._anchor_depth = 0
        self._anchor_href = None
        self._anchor_text = []

    def _finalize_card(self) -> None:
        for field_name, chunks in self._field_buffers.items():
            if not self._current_card.get(field_name):
                self._current_card[field_name] = _clean_text("".join(chunks))
        self.cards.append(self._current_card)
        self._in_card = False
        self._card_depth = 0

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        attr_map = dict(attrs)
        classes = set((attr_map.get("class") or "").split())

        if not self._in_card:
            if classes & _EMPTY_STATE_CLASSES:
                self.has_empty_state = True
            if tag in _CARD_CONTAINER_TAGS and (classes & _CARD_CLASSES):
                self._start_card()
            return

        if tag not in _VOID_TAGS:
            self._card_depth += 1

        self._handle_card_element_start(tag, attr_map, classes)

    def _handle_card_element_start(
        self,
        tag: str,
        attr_map: Dict[str, Optional[str]],
        classes: set,
    ) -> None:
        field = _match_field(classes, attr_map.get("data-field"))
        if field and tag not in _VOID_TAGS:
            self._field_stack.append((field, self._card_depth))
            self._field_buffers.setdefault(field, [])

        if tag == "a" and attr_map.get("href"):
            href = attr_map["href"].strip()
            is_job_link = ("/job-" in href) or bool(classes & {"job-link", "job-title", "title"})
            if is_job_link or not self._current_card.get("source_url"):
                self._current_card["source_url"] = href
            self._anchor_depth = self._card_depth
            self._anchor_href = href
            self._anchor_text = []

    def handle_endtag(self, tag: str) -> None:
        if not self._in_card or tag in _VOID_TAGS:
            return

        while self._field_stack and self._field_stack[-1][1] == self._card_depth:
            field_name, _ = self._field_stack.pop()
            text = _clean_text("".join(self._field_buffers.get(field_name, [])))
            if text and not self._current_card.get(field_name):
                self._current_card[field_name] = text

        if tag == "a" and self._anchor_depth == self._card_depth:
            if not self._current_card.get("title") and self._anchor_href and "/job-" in self._anchor_href:
                self._current_card["title"] = _clean_text("".join(self._anchor_text))
            self._anchor_depth = 0
            self._anchor_href = None
            self._anchor_text = []

        self._card_depth -= 1
        if self._card_depth <= 0:
            self._finalize_card()

    def handle_data(self, data: str) -> None:
        if not self._in_card:
            return
        for field_name, _ in self._field_stack:
            self._field_buffers.setdefault(field_name, []).append(data)
        if self._anchor_depth > 0:
            self._anchor_text.append(data)


class InstahyreScraper(BaseScraper):
    """Concrete BaseScraper implementation for publicly accessible Instahyre job listings."""

    def __init__(
        self,
        source_id: str = SOURCE_NAME,
        base_url: str = DEFAULT_BASE_URL,
        snapshot_dir: str = "snapshots",
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        super().__init__(source_id=source_id, base_url=base_url, snapshot_dir=snapshot_dir)
        self.timeout_seconds = timeout_seconds

    def fetch(self, url: str) -> str:
        """Fetches public HTML from Instahyre while respecting HTTP status limits."""
        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers=_REQUEST_HEADERS,
            ) as client:
                response = client.get(url)
        except httpx.TimeoutException as exc:
            raise NetworkTimeoutError(f"Timeout fetching Instahyre URL '{url}': {exc}") from exc
        except httpx.HTTPError as exc:
            raise ScraperException(f"HTTP error fetching Instahyre URL '{url}': {exc}") from exc

        if response.status_code == 429:
            raise RateLimitedError(f"HTTP 429 rate limited by Instahyre for '{url}'.")
        if response.status_code == 403:
            raise AccessDeniedError(f"HTTP 403 forbidden by Instahyre for '{url}'.")
        if response.status_code >= 400:
            raise ScraperException(
                f"Unexpected HTTP {response.status_code} response from Instahyre for '{url}'."
            )
        return response.text

    def parse(self, content: str) -> List[Dict[str, Any]]:
        """Parses Instahyre HTML into normalized job lead extraction dictionaries."""
        if not content or not content.strip():
            return []

        lowered = content.lower()
        if ("captcha" in lowered or "verify you are human" in lowered) and "employer-block" not in lowered:
            raise AccessDeniedError("Instahyre returned an anti-bot or CAPTCHA challenge page.")

        parser = _InstahyreHTMLParser()
        parser.feed(content)
        parser.close()

        if not parser.cards:
            if parser.has_empty_state:
                return []
            raise SelectorNotFoundError(
                "No Instahyre job cards found; expected DOM selectors may have changed."
            )

        return self._build_records(parser.cards)

    def _build_records(self, raw_cards: List[Dict[str, Optional[str]]]) -> List[Dict[str, Any]]:
        """Validates required fields and normalizes extracted raw card dictionaries."""
        records: List[Dict[str, Any]] = []
        for card in raw_cards:
            organization_name = _clean_text(card.get("organization_name"))
            title = _clean_text(card.get("title"))
            raw_url = _clean_text(card.get("source_url"))

            if not organization_name or not title or not raw_url:
                logger.warning(
                    "Skipping incomplete Instahyre card (org=%r, title=%r, url=%r).",
                    organization_name,
                    title,
                    raw_url,
                )
                continue

            exp_range = normalize_experience(card.get("experience"))
            exp_min, exp_max = exp_range if exp_range is not None else (None, None)
            salary_norm = normalize_salary(card.get("salary"))
            salary_text = salary_norm["original"] if salary_norm is not None else None
            location = normalize_location(card.get("location"))

            records.append({
                "organization_name": organization_name,
                "title": title,
                "description": _clean_text(card.get("description")),
                "experience_min": exp_min,
                "experience_max": exp_max,
                "salary_text": salary_text,
                "location": location,
                "source_url": urljoin(self.base_url, raw_url),
                "source_name": SOURCE_NAME,
            })
        return records
