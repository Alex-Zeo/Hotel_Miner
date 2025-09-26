from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional

from .logging import configure_logging, get_logger
from .run_pipeline import main as run_pipeline_main

DEFAULT_OUTPUT = "results/results.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the Hotel Miner pipeline")
    parser.add_argument(
        "--year",
        type=int,
        required=False,
        default=None,
        help="Target event year to process. Omit to process all years.",
    )
    parser.add_argument(
        "--max-accounts",
        type=str,
        default=None,
        help="Cap on number of accounts to process. Use a number or 'all'.",
    )
    parser.add_argument("--output", type=Path, default=Path(DEFAULT_OUTPUT), help="Output JSON file path")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    parser.add_argument(
        "--progress-footer",
        action="store_true",
        default=None,
        help="Force-enable progress footer",
    )
    parser.add_argument(
        "--no-progress-footer",
        action="store_true",
        default=None,
        help="Disable progress footer output",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    configure_logging(args.debug)
    logger = get_logger(__name__)

    if args.progress_footer and args.no_progress_footer:
        parser.error("Cannot use both --progress-footer and --no-progress-footer")

    if args.progress_footer:
        os.environ["AGENT_PROGRESS_FOOTER"] = "true"
    elif args.no_progress_footer:
        os.environ["AGENT_PROGRESS_FOOTER"] = "false"

    # Normalize max_accounts (support 'all')
    max_accounts: Optional[int]
    if args.max_accounts is None:
        max_accounts = None
    elif isinstance(args.max_accounts, str) and args.max_accounts.lower() == "all":
        max_accounts = None
    else:
        try:
            max_accounts = int(args.max_accounts)
        except (TypeError, ValueError):
            parser.error("--max-accounts must be an integer or 'all'")

    output_path = args.output
    output_path.parent.mkdir(parents=True, exist_ok=True)

    if args.year is not None:
        logger.info(
            "Starting Hotel Miner pipeline for year %s (max_accounts=%s)",
            args.year,
            max_accounts if max_accounts is not None else "all",
        )
    else:
        logger.info(
            "Starting Hotel Miner pipeline for all years (max_accounts=%s)",
            max_accounts if max_accounts is not None else "all",
        )

    try:
        result = run_pipeline_main(year=args.year, max_accounts=max_accounts, output_path=str(output_path))
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline execution failed: %s", exc)
        return 1

    metadata = result.get("metadata", {})
    logger.info(
        "Run complete: total=%s successful=%s failed=%s completion=%.2f%%",
        metadata.get("total_accounts", 0),
        metadata.get("successful_accounts", 0),
        metadata.get("failed_accounts", 0),
        metadata.get("average_completion_percentage", 0.0),
    )
    logger.info("Results written to %s", output_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())