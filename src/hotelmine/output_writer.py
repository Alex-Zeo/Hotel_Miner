from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable

from .logging import get_logger


class OutputWriterError(Exception):
    """Raised when the output writer fails to persist results."""


class OutputWriter:
    def __init__(
        self,
        output_path: str | Path,
        *,
        pretty_json: bool = False,
        backup_dir: str | Path | None = None,
        max_backups: int = 5,
    ) -> None:
        self._output_path = Path(output_path)
        self._pretty_json = pretty_json
        self._logger = get_logger(__name__)
        self._backup_dir = Path(backup_dir) if backup_dir else self._output_path.parent / "backups"
        self._max_backups = max_backups

    def write_results(self, payload: Dict[str, Any]) -> None:
        """Write the final payload to disk atomically, managing backups."""
        self._ensure_directories()
        if self._output_path.exists():
            self.backup_existing_file()
        json_kwargs = {"indent": 2} if self._pretty_json else {"separators": (",", ":")}
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False, dir=self._output_path.parent) as tmp:
                json.dump(payload, tmp, **json_kwargs)
                temp_path = Path(tmp.name)
            temp_path.replace(self._output_path)
        except OSError as exc:
            raise OutputWriterError(f"Failed to write results: {exc}") from exc
        self._logger.info("Results written to %s", self._output_path)
        self.clean_old_files()

    def prepare_output_data(
        self,
        accounts: Iterable[Dict[str, Any]],
        *,
        total_accounts: int,
        successful_accounts: int,
        failed_accounts: int,
        average_completion: float,
    ) -> Dict[str, Any]:
        timestamp = datetime.now(timezone.utc).isoformat()
        metadata = {
            "generated_at": timestamp,
            "total_accounts": total_accounts,
            "successful_accounts": successful_accounts,
            "failed_accounts": failed_accounts,
            "average_completion_percentage": round(average_completion, 2),
        }
        return {"metadata": metadata, "accounts": list(accounts)}

    def backup_existing_file(self) -> Path:
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = self._backup_dir / f"results_{timestamp}.json"
        shutil.copy2(self._output_path, backup_path)
        self._logger.info("Created backup %s", backup_path)
        return backup_path

    def clean_old_files(self) -> None:
        if not self._backup_dir.exists():
            return
        backups = sorted(self._backup_dir.glob("results_*.json"))
        excess = len(backups) - self._max_backups
        for path in backups[:max(0, excess)]:
            try:
                path.unlink()
            except OSError:
                self._logger.warning("Failed to remove old backup %s", path)

    def _ensure_directories(self) -> None:
        self._output_path.parent.mkdir(parents=True, exist_ok=True)
        self._backup_dir.mkdir(parents=True, exist_ok=True)


__all__ = ["OutputWriter", "OutputWriterError"]