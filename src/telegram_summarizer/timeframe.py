import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable


@dataclass(frozen=True, slots=True)
class TimeframeResult:
    start_date: datetime
    end_date: datetime
    description: str


TIMEFRAME_PATTERNS: dict[str, tuple[str, Callable[[int], timedelta]]] = {
    r"^(\d+)H$": ("hour", lambda n: timedelta(hours=n)),
    r"^(\d+)D$": ("day", lambda n: timedelta(days=n)),
    r"^(\d+)W$": ("week", lambda n: timedelta(weeks=n)),
    r"^(\d+)M$": ("month", lambda n: timedelta(days=n * 30)),
}


def parse_timeframe(timeframe_str: str) -> TimeframeResult:
    normalized = timeframe_str.upper().strip()
    now = datetime.now(tz=timezone.utc)

    for pattern, (unit_name, delta_func) in TIMEFRAME_PATTERNS.items():
        match = re.match(pattern, normalized)
        if match:
            value = int(match.group(1))
            delta = delta_func(value)
            unit_display = unit_name if value == 1 else f"{unit_name}s"
            return TimeframeResult(
                start_date=now - delta,
                end_date=now,
                description=f"last {value} {unit_display}",
            )

    raise ValueError(
        f"Invalid timeframe format: '{normalized}'. "
        "Use formats like 1D, 3D, 1W, 1M, 24H"
    )
