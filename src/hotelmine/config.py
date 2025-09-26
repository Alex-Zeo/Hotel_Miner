from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple

from dotenv import load_dotenv
from pydantic import BaseModel, Field, root_validator

# Load order: explicit local env without dot first, then dot variants
_ENV_FILE_CANDIDATES = ("env.local", ".env.local", ".env")
_TRUE_VALUES = {"1", "true", "yes", "on"}


def _load_environment_files() -> None:
    """Load environment files in priority order without overriding existing vars."""
    for candidate in _ENV_FILE_CANDIDATES:
        path = Path(candidate)
        if path.exists():
            load_dotenv(path, override=False)


def _get_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).lower() in _TRUE_VALUES


class Settings(BaseModel):
    api_base_url: str | None = None
    port: int = Field(default=3000, ge=0, le=65535)
    debug: bool = False
    openai_api_key: str | None = Field(default_factory=lambda: os.getenv("OPENAI_API_KEY"))
    openai_model: str = Field(default_factory=lambda: os.getenv("OPENAI_MODEL", "gpt-5"))


class AgentSettings(BaseModel):
    rate_limit: float = Field(default=2.5, gt=0)
    max_rate_limit: float = Field(default=10.0, gt=0)
    min_rate_limit: float = Field(default=1.0, gt=0)
    max_concurrent: int = Field(default=3, ge=1)
    requests_per_minute: int = Field(default=60, ge=1)
    max_retries: int = Field(default=1, ge=0)
    retry_backoff: float = Field(default=5.0, gt=0)
    page_timeout: int = Field(default=30, ge=1)
    search_timeout: int = Field(default=60, ge=1)
    min_completion: float = Field(default=25.0, ge=0.0, le=100.0)
    warn_completion: float = Field(default=50.0, ge=0.0, le=100.0)
    pretty_json: bool = False
    progress_footer: bool = True

    @root_validator(skip_on_failure=True)
    def _validate_limits(cls, values):  # type: ignore[override]
        rate_limit = values.get("rate_limit")
        max_rate_limit = values.get("max_rate_limit")
        min_rate_limit = values.get("min_rate_limit")
        if min_rate_limit and max_rate_limit and min_rate_limit > max_rate_limit:
            raise ValueError("AGENT_MIN_RATE_LIMIT cannot exceed AGENT_MAX_RATE_LIMIT")
        if rate_limit and min_rate_limit and rate_limit < min_rate_limit:
            raise ValueError("AGENT_RATE_LIMIT cannot be lower than AGENT_MIN_RATE_LIMIT")
        if rate_limit and max_rate_limit and rate_limit > max_rate_limit:
            raise ValueError("AGENT_RATE_LIMIT cannot exceed AGENT_MAX_RATE_LIMIT")
        return values


class ValidationSettings(BaseModel):
    schema_path: str = "docs/schema/mined.schema.json"
    quality_checks: bool = True
    fail_on_errors: bool = True
    verbose: bool = False

    def resolve_schema_path(self, base_dir: Path | None = None) -> Path:
        base = base_dir or Path.cwd()
        return (base / self.schema_path).resolve()


@lru_cache(maxsize=1)
def get_all_settings() -> Tuple[Settings, AgentSettings, ValidationSettings]:
    """Return application, agent, and validation settings parsed from environment."""
    _load_environment_files()

    settings = Settings(
        api_base_url=os.getenv("API_BASE_URL") or None,
        port=int(os.getenv("PORT", "3000")),
        debug=_get_bool("DEBUG", False),
    )

    agent_settings = AgentSettings(
        rate_limit=float(os.getenv("AGENT_RATE_LIMIT", "2.5")),
        max_rate_limit=float(os.getenv("AGENT_MAX_RATE_LIMIT", "10.0")),
        min_rate_limit=float(os.getenv("AGENT_MIN_RATE_LIMIT", "1.0")),
        max_concurrent=int(os.getenv("AGENT_MAX_CONCURRENT", "3")),
        requests_per_minute=int(os.getenv("AGENT_REQUESTS_PER_MINUTE", "60")),
        max_retries=int(os.getenv("AGENT_MAX_RETRIES", "1")),
        retry_backoff=float(os.getenv("AGENT_RETRY_BACKOFF", "5.0")),
        page_timeout=int(os.getenv("AGENT_PAGE_TIMEOUT", "30")),
        search_timeout=int(os.getenv("AGENT_SEARCH_TIMEOUT", "60")),
        min_completion=float(os.getenv("AGENT_MIN_COMPLETION", "25.0")),
        warn_completion=float(os.getenv("AGENT_WARN_COMPLETION", "50.0")),
        pretty_json=_get_bool("AGENT_PRETTY_JSON", False),
        progress_footer=_get_bool("AGENT_PROGRESS_FOOTER", True),
    )

    validation_settings = ValidationSettings(
        schema_path=os.getenv("VALIDATION_SCHEMA_PATH", "docs/schema/mined.schema.json"),
        quality_checks=_get_bool("VALIDATION_QUALITY_CHECKS", True),
        fail_on_errors=_get_bool("VALIDATION_FAIL_ON_ERRORS", True),
        verbose=_get_bool("VALIDATION_VERBOSE", False),
    )

    return settings, agent_settings, validation_settings


def validate_agent_settings(agent_settings: AgentSettings) -> List[str]:
    """Return configuration validation errors without raising."""
    errors: List[str] = []

    if agent_settings.max_concurrent > agent_settings.requests_per_minute:
        errors.append("AGENT_MAX_CONCURRENT cannot exceed AGENT_REQUESTS_PER_MINUTE")

    if agent_settings.warn_completion < agent_settings.min_completion:
        errors.append("AGENT_WARN_COMPLETION must be greater than or equal to AGENT_MIN_COMPLETION")

    cycle_capacity = agent_settings.requests_per_minute / max(agent_settings.max_concurrent, 1)
    if cycle_capacity < 1:
        errors.append("AGENT_REQUESTS_PER_MINUTE is too low for the configured concurrency")

    return errors


__all__ = [
    "AgentSettings",
    "Settings",
    "ValidationSettings",
    "get_all_settings",
    "validate_agent_settings",
]