"""Classify enriched contact titles for outreach targeting."""

import re
import unicodedata
from typing import Any, Dict, Tuple, Union


FOUNDER_EXEC_PATTERNS = (
    r"\b(?:co\s*)?founder\b",
    r"\b(?:ceo|cto|cfo|coo|cmo|cio|chro|cpo|cso|ciso)\b",
    r"\bchief\s+(?:[a-z]+\s+)*officer\b",
    r"\bmanaging director\b",
    r"\bexecutive director\b",
    r"\b(?:vice president|vp|svp|evp)\b",
    r"\bpresident\b",
)

HR_PATTERNS = (
    r"\brecruit(?:er|ers|ing|ment)\b",
    r"\btalent acquisition\b",
    r"\bhuman resources?\b",
    r"\bhr\b",
    r"\bhrbp\b",
    r"\bpeople operations\b",
    r"\bpeople ops\b",
    r"\bpeople and culture\b",
    r"\bpeople culture\b",
    r"\btalent partner\b",
    r"\bheadhunter\b",
    r"\bstaffing (?:manager|specialist|consultant)\b",
)

ENGINEERING_PATTERNS = (
    r"\b(?:engineering|software|technical|development|technology)"
    r"\s+(?:[a-z]+\s+){0,2}(?:manager|director|lead)\b",
    r"\b(?:head|director|manager|lead)\s+of\s+"
    r"(?:software|engineering|technology|development)\b",
    r"\b(?:tech|technical|engineering) lead\b",
    r"\b(?:software|engineering|development) team lead\b",
    r"\b(?:frontend|backend|devops|platform|infrastructure)"
    r"\s+(?:engineering\s+)?manager\b",
    r"\b(?:software|engineering) supervisor\b",
)


def _normalize_title(title: str) -> str:
    """Normalize capitalization, punctuation and whitespace."""
    title = unicodedata.normalize("NFKC", title).casefold()
    title = re.sub(r"&", " and ", title)
    title = re.sub(r"[^\w\s]|_", " ", title)
    return " ".join(title.split())


def _matches(title: str, patterns: Tuple[str, ...]) -> bool:
    """Check whether a complete role pattern matches."""
    return any(re.search(pattern, title) for pattern in patterns)


def classify_contact(
    record: Union[Dict[str, Any], str, None]
) -> Tuple[str, float]:
    """
    Classify a contact title into one of four outreach categories.

    Accepts a title string or a dictionary containing a title.

    Returns:
        A tuple of (category, confidence).

    Confidence values are heuristic rule strengths, not calibrated
    statistical probabilities.
    """
    if isinstance(record, dict):
        title = (
            record.get("title")
            or record.get("job_title")
            or record.get("position")
        )
    else:
        title = record

    if not isinstance(title, str):
        return "Other", 0.0

    title = _normalize_title(title)

    if not title:
        return "Other", 0.0

    if title in {
        "unknown", "none", "null", "n a", "na",
        "not available", "not specified"
    }:
        return "Other", 0.0

    if _matches(title, FOUNDER_EXEC_PATTERNS):
        return "Founder/Exec", 0.95

    if _matches(title, HR_PATTERNS):
        return "Recruiter/HR", 0.95

    if _matches(title, ENGINEERING_PATTERNS):
        return "Engineering Manager", 0.90

    return "Other", 0.60
