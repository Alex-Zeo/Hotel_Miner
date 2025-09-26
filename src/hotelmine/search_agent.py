from __future__ import annotations

import asyncio
import inspect
import json
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional, Tuple

from openai import AsyncOpenAI

from .config import AgentSettings, Settings
from .logging import get_logger
from .rate_limiter import RateLimiter


class SearchAgentError(Exception):
    """Base exception for the search agent."""


@dataclass
class SearchStageResult:
    stage: str
    query: str
    prompt: str
    response: Dict[str, Any] | None
    error: str | None = None


@dataclass
class AgentResult:
    stage: str
    query: str
    prompt: str
    response: Dict[str, Any] | None
    error: str | None = None
    runs: tuple[SearchStageResult, ...] = ()


class SearchAgent:
    def __init__(self, settings: Settings, agent_settings: AgentSettings) -> None:
        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY must be configured before creating SearchAgent")

        self._settings = settings
        self._agent_settings = agent_settings
        self._logger = get_logger(__name__)
        self._client = AsyncOpenAI(api_key=settings.openai_api_key)
        response_params = set(inspect.signature(self._client.responses.create).parameters)
        self._supports_response_format = "response_format" in response_params
        self._system_prompt = self._build_system_prompt()

    async def fetch_account_data(self, account: Dict[str, Any], rate_limiter: RateLimiter) -> AgentResult:
        target_year = account.get("target_year")

        # Always run year-specific
        year_query = self._build_query(account, target_year, strict=True)
        year_prompt = self._build_prompt(account, year_query, target_year, strict=True)
        self._logger.debug("Year-specific query: %s", year_query)
        year_result = await self._execute("year_specific", year_query, year_prompt, rate_limiter)

        # Always run year-agnostic search
        agnostic_query = self._build_query(account, target_year, strict=False)
        agnostic_prompt = self._build_prompt(account, agnostic_query, target_year, strict=False)
        self._logger.debug("Year-agnostic query: %s", agnostic_query)
        agnostic_result = await self._execute("year_agnostic", agnostic_query, agnostic_prompt, rate_limiter)

        # Extract JSON payloads (if any) from both responses and merge
        year_json = self._extract_json_object(year_result.response)
        agnostic_json = self._extract_json_object(agnostic_result.response)
        merged = self._merge_results(year_json, agnostic_json, target_year)

        merged_text = json.dumps(merged)
        self._logger.info(
            "Merged results: year_hotels=%s agnostic_hotels=%s merged_hotels=%s",
            len((year_json or {}).get("hotels", []) if isinstance(year_json, dict) else []),
            len((agnostic_json or {}).get("hotels", []) if isinstance(agnostic_json, dict) else []),
            len(merged.get("hotels", [])),
        )

        return AgentResult(
            stage="dual_search",
            query=f"{year_query} | {agnostic_query}",
            prompt=f"[YEAR_SPECIFIC]\n{year_prompt}\n\n[YEAR_AGNOSTIC]\n{agnostic_prompt}",
            response={"text": merged_text, "merged": merged, "sources": ("year_specific", "year_agnostic")},
            runs=(year_result, agnostic_result),
        )

    async def _execute(self, stage: str, query: str, prompt: str, rate_limiter: RateLimiter) -> SearchStageResult:
        async def _call() -> Any:
            request_kwargs = {
                "model": self._settings.openai_model,
                "input": [
                    {
                        "role": "system",
                        "content": [
                            {"type": "input_text", "text": self._system_prompt},
                        ],
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_text", "text": prompt},
                        ],
                    },
                ],
                "tools": [{"type": "web_search"}],
                "tool_choice": "auto",
                "max_output_tokens": 3500,
            }
            if self._supports_response_format:
                request_kwargs["response_format"] = {"type": "json_object"}
            return await self._client.responses.create(**request_kwargs)

        try:
            response = await rate_limiter.execute_with_retry(_call, retry_exceptions=self._retryable_exceptions())
        except Exception as exc:  # noqa: BLE001
            self._logger.error("OpenAI call failed during %s search: %s", stage, exc)
            raise SearchAgentError(f"OpenAI API error: {exc}") from exc

        if hasattr(response, "model_dump"):
            payload = response.model_dump()
        elif hasattr(response, "model_dump_json"):
            payload = json.loads(response.model_dump_json())
        elif hasattr(response, "to_dict"):
            payload = response.to_dict()
        else:
            payload = json.loads(str(response)) if isinstance(response, str) else {"raw": response}

        try:
            size_hint = len(json.dumps(payload))
        except Exception:
            size_hint = -1
        self._logger.info(
            "OpenAI response received for stage=%s query_len=%s payload_size=%s",
            stage,
            len(query),
            size_hint,
        )

        return SearchStageResult(stage=stage, query=query, prompt=prompt, response=payload)

    def _has_meaningful_text(self, payload: Dict[str, Any]) -> bool:
        try:
            for fragment in self._iter_text_fragments(payload):
                if fragment and fragment.strip():
                    return True
            return False
        except Exception:
            return False

    def _extract_json_object(self, payload: Dict[str, Any] | None) -> Dict[str, Any] | None:
        if not payload or not isinstance(payload, Dict):
            return None
        if isinstance(payload.get("merged"), dict):
            return payload["merged"]
        if {"hotels", "evidence"}.issubset(payload.keys()):
            return {
                "hotels": payload.get("hotels"),
                "evidence": payload.get("evidence"),
            }
        # Try direct text
        texts: list[str] = []
        for fragment in self._iter_text_fragments(payload):
            if isinstance(fragment, str) and fragment.strip():
                texts.append(fragment)
        for text in texts:
            try:
                obj = json.loads(text)
                if isinstance(obj, dict):
                    return obj
            except Exception:
                continue
        return None

    def _merge_results(
        self,
        year_json: Optional[Dict[str, Any]],
        agnostic_json: Optional[Dict[str, Any]],
        target_year: Optional[int],
    ) -> Dict[str, Any]:
        def iter_hotels(data: Optional[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
            if isinstance(data, dict):
                hotels = data.get("hotels", [])
                if isinstance(hotels, list):
                    for h in hotels:
                        if isinstance(h, dict):
                            yield h

        def iter_evidence(data: Optional[Dict[str, Any]]) -> Iterable[Dict[str, Any]]:
            if isinstance(data, dict):
                ev = data.get("evidence", [])
                if isinstance(ev, list):
                    for e in ev:
                        if isinstance(e, dict):
                            yield e

        merged_hotels: list[Dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for source in (year_json, agnostic_json):
            for hotel in iter_hotels(source):
                name = str(hotel.get("name") or "").strip()
                url = str(hotel.get("source_url") or hotel.get("url") or "").strip()
                key = (name.lower(), url.lower())
                if not name or not url:
                    continue
                if key in seen:
                    continue
                seen.add(key)
                # Normalize key names to our schema
                if "url" in hotel and "source_url" not in hotel:
                    hotel["source_url"] = hotel.pop("url")
                merged_hotels.append(hotel)

        # Sort: target-year first, then others
        def sort_key(h: Dict[str, Any]) -> tuple[int, str]:
            year_val = h.get("year")
            is_match = 0
            if isinstance(target_year, int) and isinstance(year_val, (int, float)):
                is_match = 0 if int(year_val) == int(target_year) else 1
            else:
                is_match = 1
            return (is_match, h.get("name") or "")

        merged_hotels.sort(key=sort_key)

        merged_evidence: list[Dict[str, Any]] = []
        ev_seen: set[tuple[str, str]] = set()
        for source in (year_json, agnostic_json):
            for ev in iter_evidence(source):
                title = str(ev.get("title") or "").strip()
                url = str(ev.get("url") or "").strip()
                key = (title.lower(), url.lower())
                if not title and not url:
                    continue
                if key in ev_seen:
                    continue
                ev_seen.add(key)
                merged_evidence.append({"title": title or None, "url": url or None})

        return {"hotels": merged_hotels, "evidence": merged_evidence}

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


    def _retryable_exceptions(self) -> Tuple[type[BaseException], ...]:
        try:
            from openai import APIError, APIConnectionError, RateLimitError

            return (APIError, APIConnectionError, RateLimitError)
        except Exception:
            return (Exception,)

    def _build_query(self, account: Dict[str, Any], target_year: Optional[int], strict: bool) -> str:
        account_name = account.get("account_name") or ""
        meeting = account.get("meeting_name") or ""
        audience = account_name.strip() or meeting.strip()
        terms = [audience]
        if strict and target_year:
            terms.append(str(target_year))
        terms.append("hotel")
        return " ".join(term for term in terms if term)

    def _build_prompt(
        self,
        account: Dict[str, Any],
        query: str,
        target_year: Optional[int],
        strict: bool,
    ) -> str:
        meeting = account.get("meeting_name")
        account_name = account.get("account_name")
        start_date = account.get("start_date")
        end_date = account.get("end_date")
        year_clause = f"Focus on the {target_year} event." if target_year else "Focus on the latest confirmed event year."
        specificity = (
            "Return only information that clearly references the target year."
            if strict
            else "Return the best available hotel information even if the year differs, but note the year precisely."
        )

        json_instruction = (
            "Respond with a single JSON object only (no markdown). Use this structure:\n"
            "{\n"
            '  "hotels": [\n'
            "    {\n"
            '      "name": "Hotel name",\n'
            '      "source_url": "https://example.com",\n'
            '      "price": {"amount": 0 or null, "currency": "USD" or null, "qualifier": "per night" or null},\n'
            '      "availability": "Availability status or null",\n'
            '      "notes": "Additional notes or null",\n'
            '      "year": 2025 or null\n'
            "    }\n"
            "  ],\n"
            '  "evidence": [\n'
            '    {"title": "Page title", "url": "https://example.com"}\n'
            '  ]\n'
            "}\n"
            "If nothing is found, return empty arrays. Use absolute URLs. Annotate the actual year mentioned on each hotel page in the `year` field."
        )
        return (
            f"Primary search query: {query}.\n"
            f"Event: {meeting} (Account: {account_name}).\n"
            f"Dates: {start_date} to {end_date}.\n"
            f"{year_clause} {specificity}\n"
            f"{json_instruction}"
        )

    @staticmethod
    def _build_system_prompt() -> str:
        return (
            "You are a hotel block research assistant. Use the web_search tool to locate real hotel block "
            "information, contracted hotels, or official booking links for the given event. Return factual "
            "data sourced from the web search results. Do not fabricate information."
        )


__all__ = ["AgentResult", "SearchAgent", "SearchAgentError", "SearchStageResult"]

