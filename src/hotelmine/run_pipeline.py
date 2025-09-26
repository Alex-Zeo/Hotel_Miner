from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import (
    AgentSettings,
    Settings,
    ValidationSettings,
    get_all_settings,
    validate_agent_settings,
)
from .data_loader import DataLoader, DataLoaderError
from .logging import get_logger, status
from .output_writer import OutputWriter
from .parser import HotelDataParser
from .rate_limiter import BatchProcessor, RateLimiter
from .search_agent import AgentResult, SearchAgent, SearchAgentError
from .trace_writer import TraceWriter


class HotelMinerPipeline:
    def __init__(
        self,
        settings: Settings,
        agent_settings: AgentSettings,
        validation_settings: ValidationSettings,
        *,
        target_year: Optional[int] = None,
        max_accounts: Optional[int] = None,
        output_path: str = "results/results.json",
    ) -> None:
        self._settings = settings
        self._agent_settings = agent_settings
        self._validation_settings = validation_settings
        self._target_year = target_year
        self._max_accounts = max_accounts
        self._logger = get_logger(__name__)
        output_path_obj = Path(output_path)

        self._data_loader = DataLoader(settings)
        self._rate_limiter = RateLimiter(agent_settings)
        self._batch_processor = BatchProcessor(self._rate_limiter)
        self._search_agent = SearchAgent(settings, agent_settings)
        self._parser = HotelDataParser(validation_settings)
        self._output_writer = OutputWriter(output_path_obj, pretty_json=agent_settings.pretty_json)
        self._trace_writer = TraceWriter(output_path_obj.parent / "traces")

    async def run(self) -> Dict[str, Any]:
        self._logger.info("Beginning pipeline run")
        accounts = await self._fetch_fresh_accounts()
        if not accounts:
            raise RuntimeError("No accounts returned from Atlanta API")

        if self._max_accounts is not None:
            self._logger.info("Applying account cap: %s", self._max_accounts)
            accounts = accounts[: self._max_accounts]

        cached_results = await self._validate_first_accounts(accounts)
        results = await self._process_accounts(accounts, cached_results)
        payload = self._prepare_payload(results)
        self._output_writer.write_results(payload)
        self._logger.info("Pipeline run complete. Results written.")
        return payload

    async def _fetch_fresh_accounts(self) -> List[Dict[str, Any]]:
        try:
            accounts = await self._data_loader.fetch_fresh_accounts(self._target_year)
        except DataLoaderError as exc:
            self._logger.error("Failed to fetch accounts: %s", exc)
            raise
        if self._target_year is not None:
            self._logger.info("Loaded %s accounts for year %s", len(accounts), self._target_year)
        else:
            self._logger.info("Loaded %s accounts across all years", len(accounts))
        return accounts

    async def _validate_first_accounts(self, accounts: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        fail_fast_limit = min(6, len(accounts))
        if fail_fast_limit == 0:
            return {}
        self._logger.info("Validating first %s accounts (fail-fast)", fail_fast_limit)
        cached: Dict[str, Dict[str, Any]] = {}
        failures = 0
        systemic_failures = 0
        systemic_markers = {"invalid_json", "empty_response", "no_response"}
        for account in accounts[:fail_fast_limit]:
            self._logger.info(
                "Validating account: %s | meeting=%s | year=%s",
                account.get("account_name"),
                account.get("meeting_name"),
                account.get("target_year"),
            )
            result = await self._process_account(account)
            cached[self._account_key(account)] = result
            if not result["hotels"]:
                failures += 1
                issues = {issue for issue in result.get("issues", []) if isinstance(issue, str)}
                has_error_issue = any("error" in issue.lower() for issue in issues)
                if result.get("stage") == "error" or issues & systemic_markers or has_error_issue:
                    systemic_failures += 1
        failure_rate = failures / fail_fast_limit
        systemic_rate = systemic_failures / fail_fast_limit
        self._logger.info(
            "Fail-fast validation failure rate: %.2f (systemic %.2f)",
            failure_rate,
            systemic_rate,
        )
        if systemic_rate > 0.5 and self._validation_settings.fail_on_errors:
            raise RuntimeError("Systematic data quality issue detected during fail-fast validation")
        if failure_rate > 0.5 and systemic_rate <= 0.5:
            self._logger.warning("High initial failure rate driven by sparse hotels; continuing with caution")
        return cached

    async def _process_accounts(
        self,
        accounts: List[Dict[str, Any]],
        cached_results: Dict[str, Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        remaining_accounts = [acc for acc in accounts if self._account_key(acc) not in cached_results]
        results: List[Dict[str, Any]] = list(cached_results.values())

        if not remaining_accounts:
            return results

        self._logger.info("Processing remaining %s accounts", len(remaining_accounts))

        async def handler(account: Dict[str, Any]) -> Dict[str, Any]:
            return await self._process_account(account)

        def progress_callback(completed: int, total: int) -> None:
            if self._agent_settings.progress_footer:
                self._logger.info("Progress: %s/%s accounts", completed, total)

        batch_results = await self._batch_processor.process_accounts(
            remaining_accounts,
            handler,
            progress_callback=progress_callback if self._agent_settings.progress_footer else None,
            error_handler=self._handle_processing_error,
        )
        results.extend(batch_results)
        return results

    async def _process_account(self, account: Dict[str, Any]) -> Dict[str, Any]:
        try:
            agent_result: AgentResult = await self._search_agent.fetch_account_data(account, self._rate_limiter)
            # Validate against the account's own target year when running across all years
            per_account_year = account.get("target_year")
            if per_account_year is None:
                end_date = account.get("end_date")
                if isinstance(end_date, str) and len(end_date) >= 4 and end_date[:4].isdigit():
                    per_account_year = int(end_date[:4])
            parsed = self._parser.parse_agent_result(account, agent_result, target_year=per_account_year)
            try:
                self._trace_writer.write_trace(account, agent_result, parsed)
            except Exception as exc:  # noqa: BLE001
                self._logger.warning("Failed to persist trace for %s: %s", account.get("meeting_name"), exc)
            return parsed
        except SearchAgentError as exc:
            self._logger.error("Search failed for %s: %s", account.get("meeting_name"), exc)
            return self._parser.create_empty_result(account, stage="error", query=None, error=str(exc))
        except Exception as exc:  # noqa: BLE001
            self._logger.exception("Unexpected error processing %s", account.get("meeting_name"))
            return self._parser.create_empty_result(account, stage="error", query=None, error=str(exc))

    async def _handle_processing_error(self, account: Dict[str, Any], error: Exception) -> Dict[str, Any]:
        return self._parser.create_empty_result(account, stage="error", query=None, error=str(error))

    def _prepare_payload(self, results: List[Dict[str, Any]]) -> Dict[str, Any]:
        total = len(results)
        successful = sum(1 for result in results if result["hotels"])
        failed = total - successful
        completion_values = [result["completion_percentage"] for result in results]
        average_completion = (sum(completion_values) / len(completion_values)) if completion_values else 0.0
        return self._output_writer.prepare_output_data(
            results,
            total_accounts=total,
            successful_accounts=successful,
            failed_accounts=failed,
            average_completion=average_completion,
        )

    def _account_key(self, account: Dict[str, Any]) -> str:
        return "|".join(
            str(part or "")
            for part in (
                account.get("account_name"),
                account.get("meeting_name"),
                account.get("start_date"),
            )
        )


async def run_pipeline(
    *,
    year: Optional[int] = None,
    max_accounts: Optional[int] = None,
    output_path: str = "results/results.json",
) -> Dict[str, Any]:
    settings, agent_settings, validation_settings = get_all_settings()
    errors = validate_agent_settings(agent_settings)
    if errors:
        raise ValueError(f"Configuration errors: {errors}")

    pipeline = HotelMinerPipeline(
        settings,
        agent_settings,
        validation_settings,
        target_year=year,
        max_accounts=max_accounts,
        output_path=output_path,
    )
    with status("Running Hotel Miner pipeline..."):
        return await pipeline.run()


def main(year: Optional[int] = None, max_accounts: Optional[int] = None, output_path: str = "results/results.json") -> Dict[str, Any]:
    return asyncio.run(run_pipeline(year=year, max_accounts=max_accounts, output_path=output_path))


__all__ = ["HotelMinerPipeline", "main", "run_pipeline"]