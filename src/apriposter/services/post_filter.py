from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

_SIZE_RANK = {"w": 10, "z": 9, "y": 8, "x": 7, "r": 6, "q": 5, "p": 4, "o": 3, "m": 2, "s": 1}
_VK_MENTION_RE = re.compile(r"\[(?:id|club)\d+\|([^\]]+)\]")
_GROUP_HASHTAG_RE = re.compile(r"(#[A-Za-zА-Яа-яЁё0-9_]+)@[A-Za-z0-9_.]+")
_EXTERNAL_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_WS_COLLAPSE_RE = re.compile(r"\s+")


@dataclass(slots=True)
class FilterResult:
    accepted: bool
    skip_reason: str | None = None
    cleaned_text: str = ""
    photo_urls: list[str] = field(default_factory=list)
    content_hash: str | None = None


def compute_content_hash(cleaned_text: str, photo_urls: list[str]) -> str:
    """Compute stable SHA-256 hash of normalized text and photo URL paths."""
    norm_text = _WS_COLLAPSE_RE.sub(" ", (cleaned_text or "").strip().lower())
    norm_photos: list[str] = []
    for url in photo_urls:
        parsed = urlparse(url.strip())
        norm_photos.append(f"{parsed.netloc}{parsed.path}")
    payload = f"{norm_text}|{'|'.join(norm_photos)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def extract_max_photo_url(photo_obj: dict[str, Any]) -> str | None:
    """Select the highest resolution photo URL from VK photo sizes."""
    sizes = photo_obj.get("sizes")
    if isinstance(sizes, list) and sizes:
        best = max(
            sizes,
            key=lambda s: (
                int(s.get("width", 0)) * int(s.get("height", 0)),
                _SIZE_RANK.get(str(s.get("type", "")), 0),
            ),
        )
        url = best.get("url")
        if url:
            return str(url)

    orig = photo_obj.get("orig_photo")
    if isinstance(orig, dict) and orig.get("url"):
        return str(orig["url"])
    return None


def clean_vk_text(raw_text: str, filter_config: dict[str, Any]) -> str:
    """Normalize VK-specific markup, group hashtags, tail phrases, replace rules, and whitespace."""
    text = raw_text or ""

    if filter_config.get("strip_vk_mentions", True):
        text = _VK_MENTION_RE.sub(r"\1", text)

    if filter_config.get("strip_group_hashtags", True):
        text = _GROUP_HASHTAG_RE.sub(r"\1", text)

    for phrase in filter_config.get("tail_cut_phrases") or []:
        phrase_clean = str(phrase).strip()
        if not phrase_clean:
            continue
        idx = text.lower().find(phrase_clean.lower())
        if idx != -1:
            text = text[:idx]

    for rule in filter_config.get("replace_rules") or []:
        if not isinstance(rule, dict):
            continue
        find_val = str(rule.get("find") or "")
        replace_val = str(rule.get("replace") or "")
        if not find_val:
            continue
        if find_val.startswith("re:"):
            pattern = find_val[3:]
            if pattern:
                try:
                    text = re.sub(pattern, replace_val, text, flags=re.IGNORECASE)
                except re.error:
                    pass
        else:
            text = text.replace(find_val, replace_val)

    lines = [line.rstrip() for line in text.splitlines()]
    text = "\n".join(lines)
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def evaluate_vk_post(
    post: dict[str, Any],
    filter_config: dict[str, Any] | None = None,
    *,
    max_age_hours: int = 24,
    now: datetime | None = None,
) -> FilterResult:
    """Strictly evaluate whether a VK post is eligible (text/photo only, no reposts/ads)."""
    cfg = filter_config or {}
    current_time = now or datetime.now(UTC)

    # 1. Reposts
    if post.get("copy_history"):
        return FilterResult(accepted=False, skip_reason="repost")

    # 2. Ads
    if post.get("marked_as_ads") == 1:
        return FilterResult(accepted=False, skip_reason="ad")

    # 3. Pinned
    if cfg.get("skip_pinned", True) and post.get("is_pinned") == 1:
        return FilterResult(accepted=False, skip_reason="pinned")

    # 4. Catch-up age window
    post_ts = post.get("date")
    if isinstance(post_ts, (int, float)) and max_age_hours > 0:
        published_at = datetime.fromtimestamp(post_ts, tz=UTC)
        if published_at < current_time - timedelta(hours=max_age_hours):
            return FilterResult(accepted=False, skip_reason="too_old")

    # 5. Strict attachment allowlist: ONLY "photo"
    attachments = post.get("attachments") or []
    photo_urls: list[str] = []
    for att in attachments:
        att_type = att.get("type")
        if att_type != "photo":
            return FilterResult(
                accepted=False,
                skip_reason=f"unsupported_attachment:{att_type or 'unknown'}",
            )
        photo_obj = att.get("photo")
        if isinstance(photo_obj, dict):
            url = extract_max_photo_url(photo_obj)
            if url:
                photo_urls.append(url)

    photo_urls = photo_urls[:10]

    # 6. Text cleanup
    raw_text = str(post.get("text") or "")
    cleaned_text = clean_vk_text(raw_text, cfg)

    if not cleaned_text and not photo_urls:
        return FilterResult(accepted=False, skip_reason="empty")

    # 7. Stop-words check (check both raw & cleaned lowercased)
    haystack = f"{raw_text}\n{cleaned_text}".lower()
    for word in cfg.get("stop_words") or []:
        w = str(word).strip().lower()
        if w and w in haystack:
            return FilterResult(accepted=False, skip_reason="stop_word")

    # 8. Optional external links check
    if cfg.get("skip_external_links", False) and _EXTERNAL_URL_RE.search(cleaned_text):
        return FilterResult(accepted=False, skip_reason="external_link")

    return FilterResult(
        accepted=True,
        cleaned_text=cleaned_text,
        photo_urls=photo_urls,
        content_hash=compute_content_hash(cleaned_text, photo_urls),
    )
