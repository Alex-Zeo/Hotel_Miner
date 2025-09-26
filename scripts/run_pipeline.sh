#!/usr/bin/env bash
set -euo pipefail

YEAR=""
MAX_ACCOUNTS="" 
OUTPUT=

CMD=(python -m src.hotelmine.app --year "" --output "")
if [[ -n "" ]]; then
  CMD+=(--max-accounts "")
fi

exec ""