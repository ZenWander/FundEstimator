import json
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Any


TRADING_START = time(9, 0)
LUNCH_START = time(11, 30)
LUNCH_END = time(13, 0)
TRADING_END = time(15, 0)


def in_window(start: time, end: time, current: time) -> bool:
    return start <= current < end


def is_trading_time(now_dt: datetime | None = None) -> bool:
    current = (now_dt or datetime.now()).time()
    return in_window(TRADING_START, LUNCH_START, current) or in_window(
        LUNCH_END, TRADING_END, current
    )


def is_lunch_break(now_dt: datetime | None = None) -> bool:
    return in_window(LUNCH_START, LUNCH_END, (now_dt or datetime.now()).time())


def close_date_for(now_dt: datetime) -> datetime.date:
    if now_dt.time() >= TRADING_END:
        base = now_dt.date()
    else:
        base = now_dt.date() - timedelta(days=1)
    if base.weekday() == 5:
        base -= timedelta(days=1)
    elif base.weekday() == 6:
        base -= timedelta(days=2)
    return base


def previous_trade_date_label(now_dt: datetime) -> str:
    if now_dt.time() >= TRADING_END:
        return now_dt.strftime("%m-%d")
    return close_date_for(now_dt).strftime("%m-%d")


def date_label_from(text: str | None, fallback: datetime | None = None) -> str:
    if text:
        try:
            return text.strip()[5:10]
        except Exception:
            pass
    return (fallback or datetime.now()).strftime("%m-%d")


def load_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def save_json(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_json_if_fresh(path: Path, max_age_minutes: int) -> dict[str, Any] | None:
    data = load_json(path)
    if not data:
        return None

    cache_time_str = str(data.get("time", "")).strip()
    if not cache_time_str:
        return data

    try:
        cache_time = datetime.strptime(cache_time_str, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return data

    age_minutes = (datetime.now() - cache_time).total_seconds() / 60
    if age_minutes > max_age_minutes:
        return None
    return data
