from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .logging import get_logger
from .search_agent import AgentResult, SearchStageResult


class TraceWriter:
    """Persist per-account traces with full agent inputs and outputs."""

    def __init__(self, base_dir: str | Path) -> None:
        self._base_dir = Path(base_dir)
        self._logger = get_logger(__name__)
        self._base_dir.mkdir(parents=True, exist_ok=True)

    def write_trace(
        self,
        account: Dict[str, Any],
        agent_result: AgentResult,
        parsed_result: Dict[str, Any],
    ) -> Path:
        timestamp = datetime.now(timezone.utc)
        slug = self._slugify(account.get("meeting_name") or account.get("account_name") or "account")
        filename = f"{timestamp.strftime('%Y%m%dT%H%M%SZ')}_{slug}.json"
        path = self._base_dir / filename

        trace_payload = {
            "generated_at": timestamp.isoformat(),
            "account": account,
            "agent_result": self._format_agent_result(agent_result),
            "parsed": parsed_result,
        }

        try:
            with path.open("w", encoding="utf-8") as handle:
                json.dump(trace_payload, handle, ensure_ascii=False, indent=2)
        except OSError as exc:  # noqa: BLE001
            self._logger.warning("Failed to write trace %s: %s", path, exc)
            raise
        else:
            self._logger.debug("Wrote trace %s", path)
            return path

    def _format_agent_result(self, agent_result: AgentResult) -> Dict[str, Any]:
        runs: List[Dict[str, Any]] = []
        for run in agent_result.runs:
            runs.append(self._format_stage_result(run))
        return {
            "stage": agent_result.stage,
            "query": agent_result.query,
            "prompt": agent_result.prompt,
            "response": agent_result.response,
            "summary": self._summarize_response(agent_result.response),
            "runs": runs,
            "error": agent_result.error,
        }

    def _format_stage_result(self, stage_result: SearchStageResult) -> Dict[str, Any]:
        return {
            "stage": stage_result.stage,
            "query": stage_result.query,
            "prompt": stage_result.prompt,
            "response": stage_result.response,
            "summary": self._summarize_response(stage_result.response),
            "error": stage_result.error,
        }

    def _summarize_response(self, response: Dict[str, Any] | None) -> Dict[str, Any] | None:
        if not isinstance(response, dict):
            return None

        output = response.get("output")
        if not isinstance(output, list):
            return None

        tool_calls: List[Dict[str, Any]] = []
        tool_results: List[Dict[str, Any]] = []
        messages: List[str] = []

        for item in output:
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "web_search_call":
                action = item.get("action")
                if isinstance(action, dict):
                    tool_calls.append(action)
            elif item_type in {"web_search_results", "tool_result"}:
                content = item.get("content")
                if isinstance(content, list):
                    cleaned = []
                    for entry in content:
                        if isinstance(entry, dict):
                            cleaned.append({k: entry.get(k) for k in ("title", "url", "snippet", "breadcrumb")})
                    if cleaned:
                        tool_results.extend(cleaned)
            elif item_type == "message":
                for payload in item.get("content", []):
                    if isinstance(payload, dict) and payload.get("type") == "output_text":
                        text = payload.get("text")
                        if isinstance(text, str):
                            messages.append(text)

        summary: Dict[str, Any] = {}
        if tool_calls:
            summary["tool_calls"] = tool_calls
        if tool_results:
            summary["tool_results"] = tool_results
        if messages:
            summary["messages"] = messages
        return summary or None

    def _slugify(self, value: str) -> str:
        slug = re.sub(r"[^A-Za-z0-9]+", "-", value.strip().lower())
        slug = slug.strip("-") or "account"
        return slug[:80]


__all__ = ["TraceWriter"]
