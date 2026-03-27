from __future__ import annotations

from datetime import datetime, timezone
import sys


def trace(enabled: bool, message: str) -> None:
    if not enabled:
        return
    timestamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    print(f"[trace {timestamp}] {message}", file=sys.stderr, flush=True)
