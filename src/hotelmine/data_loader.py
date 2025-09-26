from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from .config import Settings
from .logging import get_logger
from .miner import transform_many

ATLANTA_API_URL = "https://svfmo.atlanta.net/api/svmeetingindexdata.asp"
ATLANTA_AUTH_VALUE = "@ACVBINTERNAL209383"


class DataLoaderError(Exception):
    """Raised when the data loader encounters a fatal error."""


class DataLoader:
    def __init__(self, settings: Settings, *, timeout: float = 30.0) -> None:
        self._settings = settings
        self._timeout = timeout
        self._logger = get_logger(__name__)
        self._website_cache: Dict[str, str] = {}

    async def fetch_fresh_accounts(self, target_year: Optional[int] = None) -> List[Dict[str, Any]]:
        """Fetch live account data from the Atlanta API."""
        url = self._settings.api_base_url or ATLANTA_API_URL
        params = {"authval": ATLANTA_AUTH_VALUE}
        timeout = httpx.Timeout(self._timeout, read=self._timeout)

        self._logger.info("Fetching Atlanta API data from %s", url)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                response = await client.get(url, params=params)
                response.raise_for_status()
        except httpx.HTTPError as exc:
            self._logger.error("Atlanta API request failed: %s", exc)
            raise DataLoaderError(f"Failed to fetch data from Atlanta API: {exc}") from exc

        try:
            payload = response.json()
        except json.JSONDecodeError as exc:
            raise DataLoaderError(f"Invalid JSON payload from Atlanta API: {exc}") from exc

        records = payload.get("data")
        if not isinstance(records, list):
            self._logger.error("Atlanta API response missing 'data' array")
            raise DataLoaderError("Atlanta API response missing 'data' array")

        normalized = transform_many(records)
        if target_year is not None:
            normalized = [record for record in normalized if record.get("target_year") == target_year]

        self._logger.info("Fetched %s records; post-filter=%s", len(records), len(normalized))
        return normalized

    def load_accounts_from_json(self, path: str | Path) -> List[Dict[str, Any]]:
        """Load account data from a JSON file for offline validation."""
        file_path = Path(path)
        with file_path.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if isinstance(payload, dict) and "data" in payload:
            records = payload["data"]
        elif isinstance(payload, list):
            records = payload
        else:
            raise DataLoaderError("Unsupported JSON structure for account import")
        return transform_many(records)

    def load_accounts_from_csv(self, path: str | Path) -> List[Dict[str, Any]]:
        """Load account data from a CSV export."""
        file_path = Path(path)
        with file_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            records = list(reader)
        return transform_many(records)

    def resolve_primary_website(self, account: Dict[str, Any]) -> Optional[str]:
        """Return a cached primary website for reuse during processing."""
        account_name = account.get("account_name")
        if not account_name:
            return account.get("primary_website")
        if account_name in self._website_cache:
            return self._website_cache[account_name]
        primary = account.get("primary_website")
        if isinstance(primary, str):
            self._website_cache[account_name] = primary
        return primary


__all__ = ["ATLANTA_API_URL", "DataLoader", "DataLoaderError"]