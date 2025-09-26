from __future__ import annotations

import json
import re
from typing import Any, Dict, Iterable, List, Optional

from .config import ValidationSettings
from .logging import get_logger
from .search_agent import AgentResult
from .year_matcher import extract_years, has_year_match


class ParserError(Exception):
    """Raised when parsing of the OpenAI response fails."""


class HotelDataParser:
    def __init__(self, validation_settings: ValidationSettings) -> None:
        self._settings = validation_settings
        self._logger = get_logger(__name__)

    def parse_agent_result(
        self,
        account: Dict[str, Any],
        agent_result: AgentResult,
        *,
        target_year: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Parse an agent result into a normalized payload."""
        if agent_result.response is None:
            self._logger.warning(
                "No response for account=%s stage=%s; query=%s",
                account.get("account_name"),
                agent_result.stage,
                agent_result.query,
            )
            return self.create_empty_result(
                account,
                stage=agent_result.stage,
                query=agent_result.query,
                error=agent_result.error or "no_response",
            )

        response_payload = agent_result.response
        parsed_json: Optional[Dict[str, Any]] = None
        raw_text: Optional[str] = None

        if isinstance(response_payload, dict):
            merged_payload = response_payload.get("merged")
            if isinstance(merged_payload, dict):
                parsed_json = merged_payload
            elif {"hotels", "evidence"}.issubset(response_payload.keys()):
                parsed_json = {
                    "hotels": response_payload.get("hotels"),
                    "evidence": response_payload.get("evidence"),
                }

        if parsed_json is None:
            raw_text = self._extract_text(response_payload)
            if not raw_text:
                self._logger.warning(
                    "Empty response text for account=%s stage=%s; keys=%s",
                    account.get("account_name"),
                    agent_result.stage,
                    list(response_payload.keys()) if isinstance(response_payload, dict) else type(response_payload).__name__
                )
                return self.create_empty_result(
                    account,
                    stage=agent_result.stage,
                    query=agent_result.query,
                    error="empty_response",
                    raw_response=response_payload,
                )

            parsed_json = self._load_json(raw_text)
            if parsed_json is None:
                self._logger.warning(
                    "Invalid JSON for account=%s stage=%s; text_len=%s",
                    account.get("account_name"),
                    agent_result.stage,
                    len(raw_text),
                )
                return self.create_empty_result(
                    account,
                    stage=agent_result.stage,
                    query=agent_result.query,
                    error="invalid_json",
                    raw_response=response_payload,
                    raw_text=raw_text,
                )
        else:
            raw_text = json.dumps(parsed_json, separators=(",", ":"), ensure_ascii=False)

        hotels = self._normalize_hotels(parsed_json.get("hotels", []))
        evidence = self._normalize_evidence(parsed_json.get("evidence", []))
        completion = self._calculate_completion_percentage(hotels)
        year_match = self.check_year_mismatch(hotels, target_year)
        issues: List[str] = []
        if self._settings.quality_checks and target_year and year_match is False:
            issues.append(f"Hotel data references a year different from target {target_year}")

        if hotels:
            self._logger.info(
                "Parsed %s hotels for account=%s stage=%s completion=%.2f%% year_match=%s",
                len(hotels),
                account.get("account_name"),
                agent_result.stage,
                completion,
                year_match,
            )
        else:
            self._logger.warning(
                "No hotels parsed for account=%s stage=%s; issues=%s",
                account.get("account_name"),
                agent_result.stage,
                issues or ["no_hotels"],
            )

        return {
            "account": account,
            "stage": agent_result.stage,
            "query": agent_result.query,
            "prompt": agent_result.prompt,
            "hotels": hotels,
            "evidence": evidence,
            "completion_percentage": completion,
            "hotel_page_year_match": year_match,
            "issues": issues,
            "raw_response": response_payload if self._settings.verbose else None,
            "raw_text": raw_text if self._settings.verbose else None,
        }

    def create_empty_result(
        self,
        account: Dict[str, Any],
        *,
        stage: Optional[str],
        query: Optional[str],
        error: str,
        raw_response: Optional[Dict[str, Any]] = None,
        raw_text: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {
            "account": account,
            "stage": stage,
            "query": query,
            "prompt": None,
            "hotels": [],
            "evidence": [],
            "completion_percentage": 0.0,
            "hotel_page_year_match": None,
            "issues": [error],
            "raw_response": raw_response if self._settings.verbose else None,
            "raw_text": raw_text if self._settings.verbose else None,
        }

    def _extract_text(self, payload: Dict[str, Any]) -> str:
        if not isinstance(payload, dict):
            return ""

        fragments: List[str] = []
        for fragment in self._iter_text_fragments(payload):
            if isinstance(fragment, str):
                normalized = fragment.strip()
                if normalized:
                    fragments.append(normalized)
        return "\n".join(fragments) if fragments else ""

    def _iter_text_fragments(self, payload: Dict[str, Any]) -> Iterable[str]:
        if not isinstance(payload, dict):
            return

        output_text = payload.get("output_text")
        if isinstance(output_text, str):
            yield output_text

        direct_text = payload.get("text")
        if isinstance(direct_text, str):
            yield direct_text

        output = payload.get("output")
        if isinstance(output, list):
            for item in output:
                if isinstance(item, dict):
                    item_text = item.get("text")
                    if isinstance(item_text, str):
                        yield item_text
                    yield from self._extract_from_content(item.get("content"))

        data_blocks = payload.get("data")
        if isinstance(data_blocks, list):
            for block in data_blocks:
                if isinstance(block, dict):
                    yield from self._extract_from_content(block.get("content"))

        choices = payload.get("choices")
        if isinstance(choices, list):
            for choice in choices:
                if isinstance(choice, dict):
                    message = choice.get("message")
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str):
                            yield content
                        elif isinstance(content, list):
                            for part in content:
                                if isinstance(part, dict):
                                    text = part.get("text") or part.get("content")
                                    if isinstance(text, str):
                                        yield text

    def _extract_from_content(self, content: Any) -> Iterable[str]:
        if not isinstance(content, list):
            return
        for part in content:
            if isinstance(part, dict):
                text = part.get("text")
                if isinstance(text, str):
                    yield text
                nested_content = part.get("content")
                if isinstance(nested_content, str):
                    yield nested_content
            elif isinstance(part, str):
                yield part

    def _load_json(self, text: str) -> Optional[Dict[str, Any]]:
        decoder = json.JSONDecoder()
        for candidate in self._iter_json_candidates(text):
            snippet = candidate.strip()
            if not snippet:
                continue
            try:
                return decoder.raw_decode(snippet)[0]
            except json.JSONDecodeError:
                continue
        self._logger.debug("Failed to decode JSON: %s", text)
        return None

    def _iter_json_candidates(self, text: str) -> Iterable[str]:
        yield text

        for match in re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL):
            yield match

        first = text.find("{")
        last = text.rfind("}")
        if 0 <= first < last:
            yield text[first : last + 1]

    def _normalize_hotels(self, hotels: Iterable[Any]) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        for entry in hotels or []:
            if not isinstance(entry, dict):
                continue
            name = self._clean_str(entry.get("name"))
            source_url = self._clean_str(entry.get("source_url") or entry.get("url"))
            if not name:
                continue
            price = self._validate_price(entry.get("price"))
            availability = self._clean_str(entry.get("availability"))
            notes = self._clean_str(entry.get("notes"))
            year_value = entry.get("year")
            year = int(year_value) if isinstance(year_value, (int, float)) else None
            if year is None:
                year_candidates = extract_years(" ".join(filter(None, [notes, availability, name])))
                year = max(year_candidates) if year_candidates else None

            normalized.append(
                {
                    "name": name,
                    "source_url": source_url,
                    "price": price,
                    "availability": availability,
                    "notes": notes,
                    "year": year,
                }
            )
        return normalized

    def _validate_price(self, price: Any) -> Dict[str, Any]:
        amount: Optional[float] = None
        currency: Optional[str] = None
        qualifier: Optional[str] = None

        if isinstance(price, dict):
            amount = self._parse_amount(price.get("amount"))
            currency = self._clean_str(price.get("currency")) or None
            qualifier = self._clean_str(price.get("qualifier")) or None
        elif isinstance(price, (int, float)):
            amount = float(price)
        elif isinstance(price, str):
            qualifier = price.strip()
            amount = self._parse_amount(price)
            currency = self._guess_currency(price)

        return {
            "amount": amount,
            "currency": currency,
            "qualifier": qualifier,
        }

    def _normalize_evidence(self, evidence: Iterable[Any]) -> List[Dict[str, Any]]:
        normalized: List[Dict[str, Any]] = []
        for item in evidence or []:
            if isinstance(item, dict):
                title = self._clean_str(item.get("title"))
                url = self._clean_str(item.get("url"))
            else:
                title = self._clean_str(item)
                url = None
            if not title and not url:
                continue
            normalized.append({"title": title, "url": url})
        return normalized

    def check_year_mismatch(self, hotels: Iterable[Dict[str, Any]], target_year: Optional[int]) -> Optional[bool]:
        if target_year is None:
            return None
        hotel_years = {hotel.get("year") for hotel in hotels if hotel.get("year")}
        hotel_years = {int(year) for year in hotel_years if isinstance(year, (int, float))}
        if has_year_match(target_year, hotel_years):
            return True
        if hotel_years:
            return False
        return None

    def _calculate_completion_percentage(self, hotels: List[Dict[str, Any]]) -> float:
        if not hotels:
            return 0.0
        total_possible = len(hotels) * 4  # name, source_url, price.amount, availability/notes
        score = 0
        for hotel in hotels:
            if hotel.get("name"):
                score += 1
            if hotel.get("source_url"):
                score += 1
            price = hotel.get("price") or {}
            if isinstance(price, dict) and price.get("amount") is not None:
                score += 1
            if hotel.get("availability") or hotel.get("notes"):
                score += 1
        return round((score / total_possible) * 100, 2)

    def _parse_amount(self, value: Any) -> Optional[float]:
        if isinstance(value, (int, float)):
            return float(value)
        if isinstance(value, str):
            digits = "".join(ch for ch in value if ch.isdigit() or ch == ".")
            if digits:
                try:
                    return float(digits)
                except ValueError:
                    return None
        return None

    def _guess_currency(self, value: str) -> Optional[str]:
        if "$" in value:
            return "USD"
        for code in ("USD", "CAD", "EUR", "GBP"):
            if code in value.upper():
                return code
        return None

    def _clean_str(self, value: Any) -> str:
        if value is None:
            return ""
        return str(value).strip()


__all__ = ["HotelDataParser", "ParserError"]