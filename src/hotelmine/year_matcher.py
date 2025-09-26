from __future__ import annotations

import re
from typing import Iterable, Set

_YEAR_PATTERN = re.compile(r"\b(?:19|20)\d{2}\b")


def extract_years(text: str) -> Set[int]:
    """Extract plausible years from a block of text."""
    if not text:
        return set()
    years: Set[int] = set()
    for match in _YEAR_PATTERN.finditer(text):
        year = int(match.group(0))
        if 1990 <= year <= 2100:
            years.add(year)
    return years


def has_year_match(target_year: int, candidates: Iterable[int]) -> bool:
    """Return True if target year is present in candidate years."""
    return target_year in set(candidates)


def best_year_match(target_year: int, candidates: Iterable[int]) -> int | None:
    """Return the candidate year closest to the target year."""
    candidate_set = set(candidates)
    if not candidate_set:
        return None
    return min(candidate_set, key=lambda year: (abs(year - target_year), year))


__all__ = ["best_year_match", "extract_years", "has_year_match"]