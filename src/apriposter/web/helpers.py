from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.engine import make_url


def split_lines(raw: str) -> list[str]:
    return [line.strip() for line in raw.replace(",", "\n").splitlines() if line.strip()]


def parse_url_buttons(raw: str) -> list[dict[str, str]]:
    """Parse lines of 'Label | https://example.com' into Telegram URL button dicts."""
    buttons: list[dict[str, str]] = []
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        label, url = line.split("|", 1)
        label_clean = label.strip()
        url_clean = url.strip()
        if label_clean and url_clean.startswith(("http://", "https://", "tg://")):
            buttons.append({"text": label_clean, "url": url_clean})
    return buttons


def format_url_buttons(buttons: list[dict[str, str]] | None) -> str:
    if not buttons:
        return ""
    return "\n".join(
        f"{b.get('text', '').strip()} | {b.get('url', '').strip()}"
        for b in buttons
        if b.get("text") and b.get("url")
    )


def parse_replace_rules(raw: str) -> list[dict[str, str]]:
    """Parse lines of 'Find => Replace' into replace rule dicts."""
    rules: list[dict[str, str]] = []
    for line in (raw or "").splitlines():
        if "=>" not in line:
            continue
        find_part, replace_part = line.split("=>", 1)
        find_clean = find_part.strip()
        replace_clean = replace_part.strip()
        if find_clean:
            rules.append({"find": find_clean, "replace": replace_clean})
    return rules


def format_replace_rules(rules: list[dict[str, str]] | None) -> str:
    if not rules:
        return ""
    return "\n".join(
        f"{r.get('find', '')} => {r.get('replace', '')}"
        for r in rules
        if isinstance(r, dict) and r.get("find")
    )


def parse_local_datetime(raw: str) -> datetime | None:
    value = (raw or "").strip()
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        local_tz = datetime.now().astimezone().tzinfo
        dt = dt.replace(tzinfo=local_tz)
    return dt.astimezone(UTC)


def format_local_datetime(dt: datetime | None) -> str:
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone().strftime("%Y-%m-%dT%H:%M")


def sqlite_file_info(database_url: str) -> tuple[str, str]:
    url = make_url(database_url)
    if not url.drivername.startswith("sqlite"):
        return (str(url.drivername), "External DB")
    if not url.database or url.database == ":memory:":
        return (":memory:", "0 KB")
    p = Path(url.database)
    if not p.exists():
        return (str(p), "не создан")
    size_kb = p.stat().st_size / 1024
    return (str(p), f"{size_kb:.1f} KB")
