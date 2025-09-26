from __future__ import annotations

import asyncio
import inspect
import time
from collections import deque
from typing import Any, Awaitable, Callable, Deque, Dict, List, Optional, Sequence, Tuple

from .config import AgentSettings
from .logging import get_logger


Retryable = Callable[..., Awaitable[Any]]


class RateLimiter:
    """Async rate limiter combining concurrency, RPM, and pacing controls."""

    def __init__(self, settings: AgentSettings) -> None:
        self._settings = settings
        self._semaphore = asyncio.Semaphore(settings.max_concurrent)
        self._timestamps: Deque[float] = deque()
        self._timestamps_lock = asyncio.Lock()
        self._last_request: float = 0.0
        self._logger = get_logger(__name__)
        self._total_requests = 0

    async def __aenter__(self) -> "RateLimiter":
        await self._semaphore.acquire()
        await self._throttle()
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:  # type: ignore[override]
        self._semaphore.release()

    async def execute_with_retry(
        self,
        func: Retryable,
        *args: Any,
        retry_exceptions: Tuple[type[BaseException], ...] = (Exception,),
        **kwargs: Any,
    ) -> Any:
        attempts = self._settings.max_retries + 1
        delay = self._settings.rate_limit
        for attempt in range(1, attempts + 1):
            try:
                async with self:
                    result = await func(*args, **kwargs)
                    self._total_requests += 1
                    return result
            except retry_exceptions as exc:  # type: ignore[misc]
                if attempt >= attempts:
                    raise
                delay = min(delay * self._settings.retry_backoff, self._settings.max_rate_limit)
                self._logger.warning(
                    "Retrying after error (%s/%s): %s",
                    attempt,
                    attempts,
                    exc,
                )
                await asyncio.sleep(delay)

    async def _throttle(self) -> None:
        min_interval = self._settings.rate_limit
        async with self._timestamps_lock:
            now = time.monotonic()
            elapsed = now - self._last_request
            if elapsed < min_interval:
                await asyncio.sleep(min_interval - elapsed)
                now = time.monotonic()
            window = 60.0
            while self._timestamps and now - self._timestamps[0] > window:
                self._timestamps.popleft()
            if len(self._timestamps) >= self._settings.requests_per_minute:
                wait_time = window - (now - self._timestamps[0])
                if wait_time > 0:
                    await asyncio.sleep(wait_time)
                    now = time.monotonic()
                    while self._timestamps and now - self._timestamps[0] > window:
                        self._timestamps.popleft()
            self._timestamps.append(now)
            self._last_request = now

    def get_stats(self) -> Dict[str, Any]:
        return {
            "inflight": self._settings.max_concurrent - self._semaphore._value,  # type: ignore[attr-defined]
            "recent_requests": len(self._timestamps),
            "total_requests": self._total_requests,
        }

    def recommended_batch_size(self) -> int:
        rpm_limit = self._settings.requests_per_minute
        base_batch = max(rpm_limit // 4, self._settings.max_concurrent * 3, 5)
        return max(1, min(base_batch, rpm_limit))

    @property
    def max_concurrent(self) -> int:
        return self._settings.max_concurrent

    @property
    def requests_per_minute(self) -> int:
        return self._settings.requests_per_minute


class BatchProcessor:
    """Process accounts in manageable batches with progress reporting."""

    def __init__(self, rate_limiter: RateLimiter) -> None:
        self._rate_limiter = rate_limiter
        self._logger = get_logger(__name__)

    async def process_accounts(
        self,
        accounts: Sequence[Dict[str, Any]],
        handler: Callable[[Dict[str, Any]], Awaitable[Any]],
        *,
        progress_callback: Optional[Callable[[int, int], None]] = None,
        error_handler: Optional[Callable[[Dict[str, Any], Exception], Any]] = None,
    ) -> List[Any]:
        total = len(accounts)
        processed = 0
        results: List[Any] = []
        batch_size = self._rate_limiter.recommended_batch_size()

        for start in range(0, total, batch_size):
            batch = accounts[start : start + batch_size]
            tasks = [
                asyncio.create_task(
                    self._process_single(account, handler, error_handler)
                )
                for account in batch
            ]
            for task in asyncio.as_completed(tasks):
                result = await task
                results.append(result)
                processed += 1
                if progress_callback:
                    progress_callback(processed, total)

        return results

    async def _process_single(
        self,
        account: Dict[str, Any],
        handler: Callable[[Dict[str, Any]], Awaitable[Any]],
        error_handler: Optional[Callable[[Dict[str, Any], Exception], Any]],
    ) -> Any:
        try:
            return await handler(account)
        except Exception as exc:  # noqa: BLE001
            self._logger.error("Error processing account %s: %s", account.get("account_name"), exc)
            if error_handler is not None:
                if inspect.iscoroutinefunction(error_handler):
                    return await error_handler(account, exc)
                return error_handler(account, exc)
            raise


__all__ = ["BatchProcessor", "RateLimiter"]