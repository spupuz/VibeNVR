import json
from datetime import datetime, timedelta

DAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def _parse_minutes(time_str: str) -> int:
    """Convert 'HH:MM' (including '24:00') to minutes since midnight."""
    if not isinstance(time_str, str) or ":" not in time_str:
        return 0
    try:
        hh, mm = time_str.strip().split(":", 1)
        h, m = int(hh), int(mm)
        if h == 24 and m == 0:
            return 24 * 60
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except (ValueError, TypeError):
        pass
    return 0


def _get_day_windows(config: dict, day_name: str, parsed_windows: dict) -> list[tuple[int, int]]:
    """Return list of (start_min, end_min) tuples for the given day if enabled."""
    if not config.get(f"schedule_{day_name}", True):
        return []

    if day_name in parsed_windows and isinstance(parsed_windows[day_name], list):
        windows = []
        for win in parsed_windows[day_name]:
            if isinstance(win, dict) and "start" in win and "end" in win:
                windows.append((_parse_minutes(win["start"]), _parse_minutes(win["end"])))
        if windows:
            return windows

    start_str = config.get(f"schedule_{day_name}_start") or "00:00"
    end_str = config.get(f"schedule_{day_name}_end") or "23:59"
    return [(_parse_minutes(start_str), _parse_minutes(end_str))]


def is_schedule_active(config: dict, now: datetime | None = None) -> bool:
    """Evaluate whether motion detection should be active at `now`.

    Supports:
    - Multiple active windows per day via `schedule_windows` JSON.
    - Overnight windows where `start > end` (e.g. 17:00 -> 08:00 next day).
    - Legacy single-window `schedule_<day>_start` / `schedule_<day>_end` fallback.
    """
    if config.get("detect_motion_mode", "Always") != "Working Schedule":
        return True

    if now is None:
        now = datetime.now()

    raw_windows = config.get("schedule_windows")
    parsed_windows = {}
    if isinstance(raw_windows, str) and raw_windows.strip():
        try:
            loaded = json.loads(raw_windows)
            if isinstance(loaded, dict):
                parsed_windows = loaded
        except (json.JSONDecodeError, TypeError):
            parsed_windows = {}
    elif isinstance(raw_windows, dict):
        parsed_windows = raw_windows

    now_min = now.hour * 60 + now.minute
    today_name = DAYS[now.weekday()]
    yesterday_name = DAYS[(now - timedelta(days=1)).weekday()]

    # 1. Check today's windows
    for start_min, end_min in _get_day_windows(config, today_name, parsed_windows):
        if start_min <= end_min:
            if start_min <= now_min <= end_min:
                return True
        else:
            # Overnight window starting today (e.g. 17:00 -> 08:00): active from start_min until midnight
            if now_min >= start_min:
                return True

    # 2. Check yesterday's overnight windows carrying into today (00:00 -> end_min)
    for start_min, end_min in _get_day_windows(config, yesterday_name, parsed_windows):
        if start_min > end_min and now_min <= end_min:
            return True

    return False
