from __future__ import annotations

import logging as _logging
from contextlib import contextmanager
from typing import Generator

from rich.console import Console
from rich.logging import RichHandler

_console = Console()


def configure_logging(debug: bool = False) -> None:
    """Configure application-wide logging with Rich formatting."""
    level = _logging.DEBUG if debug else _logging.INFO
    handler = RichHandler(
        console=_console,
        rich_tracebacks=True,
        show_path=False,
        markup=True,
    )
    _logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="%H:%M:%S",
        handlers=[handler],
    )


def get_logger(name: str) -> _logging.Logger:
    """Return a module-level logger."""
    return _logging.getLogger(name)


@contextmanager
def status(message: str) -> Generator[None, None, None]:
    """Context manager for transient status lines in the console."""
    with _console.status(message, spinner="dots"):
        yield


__all__ = ["configure_logging", "get_logger", "status"]