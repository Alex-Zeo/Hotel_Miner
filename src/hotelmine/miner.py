from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import urlparse

from .year_matcher import extract_years

_DATE_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d")


@dataclass
class NormalizedAccount:
    account_name: str
    meeting_name: str
    start_date: Optional[str]
    end_date: Optional[str]
    primary_website: Optional[str]
    meeting_website: Optional[str]
    conference_website: Optional[str]
    website_domain: Optional[str]
    target_year: Optional[int]
    raw: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "account_name": self.account_name,
            "meeting_name": self.meeting_name,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "primary_website": self.primary_website,
            "meeting_website": self.meeting_website,
            "conference_website": self.conference_website,
            "website_domain": self.website_domain,
            "target_year": self.target_year,
            "raw": self.raw,
        }


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _parse_date(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _normalize_url(value: Any) -> Optional[str]:
    text = _clean_text(value)
    if not text:
        return None
    if not text.startswith("http://") and not text.startswith("https://"):
        text = f"https://{text}"
    parsed = urlparse(text)
    if not parsed.scheme or not parsed.netloc:
        return None
    normalized = parsed._replace(path=parsed.path or "/").geturl()
    return normalized.rstrip("/")


def _extract_domain(url: Optional[str]) -> Optional[str]:
    if not url:
        return None
    parsed = urlparse(url)
    return parsed.netloc.lower() if parsed.netloc else None


def _infer_target_year(
    record: Dict[str, Any],
    start_date: Optional[str],
    end_date: Optional[str],
) -> Optional[int]:
    for candidate in (end_date, start_date):
        if candidate:
            return int(candidate[:4])
    meeting_name = _clean_text(record.get("Meetingname"))
    years = extract_years(meeting_name)
    return max(years) if years else None


def transform(record: Dict[str, Any]) -> NormalizedAccount:
    meeting_website = _normalize_url(record.get("Convention_Meeting_website"))
    conference_website = _normalize_url(record.get("Conference_website"))
    primary_website = _normalize_url(record.get("website")) or meeting_website or conference_website

    start_date = _parse_date(record.get("Start_date"))
    end_date = _parse_date(record.get("End_date"))
    target_year = _infer_target_year(record, start_date, end_date)

    return NormalizedAccount(
        account_name=_clean_text(record.get("Accountname")),
        meeting_name=_clean_text(record.get("Meetingname")),
        start_date=start_date,
        end_date=end_date,
        primary_website=primary_website,
        meeting_website=meeting_website,
        conference_website=conference_website,
        website_domain=_extract_domain(primary_website),
        target_year=target_year,
        raw=record,
    )


def transform_many(records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [transform(record).to_dict() for record in records]


__all__ = ["NormalizedAccount", "transform", "transform_many"]