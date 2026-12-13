from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx

VK_API_BASE = "https://api.vk.com/method"
VK_API_VERSION = "5.199"
RETRYABLE_VK_ERRORS = {6, 29}  # 6: Too many requests per second, 29: Rate limit reached


class VkApiError(RuntimeError):
    """Raised when VK API returns an error payload."""

    def __init__(self, code: int, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"VK API error {code}: {message}")


@dataclass(slots=True)
class ResolvedVkSource:
    owner_id: int
    screen_name: str | None
    title: str


class _AsyncRateLimiter:
    """Simple async rate limiter enforcing minimum interval between requests."""

    def __init__(self, min_interval_sec: float = 0.35) -> None:
        self._min_interval = min_interval_sec
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()


def extract_vk_identifier(raw_input: str) -> str:
    """Normalize a VK URL, @mention, or screen name into a clean identifier."""
    value = raw_input.strip()
    if not value:
        raise ValueError("VK source cannot be empty")
    if value.startswith("@"):
        value = value[1:]
    if "vk.com/" in value or "vk.ru/" in value:
        if not value.startswith(("http://", "https://")):
            value = f"https://{value}"
        parsed = urlparse(value)
        path = parsed.path.strip("/")
        if "/" in path:
            path = path.split("/", 1)[0]
        return path
    return value


class VkClient:
    """Async VK API v5.199 client with rate limiting and retry backoff."""

    def __init__(
        self,
        token: str,
        http_client: httpx.AsyncClient | None = None,
        min_interval_sec: float = 0.35,
    ) -> None:
        self._token = token
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=20.0)
        self._limiter = _AsyncRateLimiter(min_interval_sec=min_interval_sec)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def call(self, method: str, params: dict[str, Any]) -> Any:
        if not self._token:
            raise VkApiError(5, "VK_TOKEN is not configured")

        payload = {
            **params,
            "access_token": self._token,
            "v": VK_API_VERSION,
        }

        backoff = 0.8
        for attempt in range(4):
            await self._limiter.acquire()
            resp = await self._client.post(f"{VK_API_BASE}/{method}", data=payload)
            resp.raise_for_status()
            data = resp.json()

            if "error" in data:
                err = data["error"]
                code = int(err.get("error_code", 0))
                msg = str(err.get("error_msg", "Unknown VK error"))
                if code in RETRYABLE_VK_ERRORS and attempt < 3:
                    await asyncio.sleep(backoff)
                    backoff *= 2
                    continue
                raise VkApiError(code, msg)

            return data.get("response")

        raise VkApiError(6, "Exceeded retries for VK API")

    async def resolve_source(self, raw_input: str) -> ResolvedVkSource:
        """Resolve a VK URL, numeric ID, or screen name into owner_id and title."""
        ident = extract_vk_identifier(raw_input)

        # Direct numeric owner_id (e.g. "-123456" or "123456")
        if re.fullmatch(r"-?\d+", ident):
            owner_id = int(ident)
            title = await self._fetch_title(owner_id)
            return ResolvedVkSource(owner_id=owner_id, screen_name=None, title=title)

        # club123 / public123 / id123 patterns
        m_group = re.fullmatch(r"(?:club|public)(\d+)", ident, re.IGNORECASE)
        if m_group:
            owner_id = -int(m_group.group(1))
            title = await self._fetch_title(owner_id, fallback=ident)
            return ResolvedVkSource(owner_id=owner_id, screen_name=ident, title=title)

        m_user = re.fullmatch(r"id(\d+)", ident, re.IGNORECASE)
        if m_user:
            owner_id = int(m_user.group(1))
            title = await self._fetch_title(owner_id, fallback=ident)
            return ResolvedVkSource(owner_id=owner_id, screen_name=ident, title=title)

        resolved = await self.call("utils.resolveScreenName", {"screen_name": ident})
        if not resolved or not isinstance(resolved, dict) or "object_id" not in resolved:
            raise ValueError(f"Could not resolve VK source: {raw_input}")

        obj_type = resolved.get("type")
        obj_id = int(resolved["object_id"])
        owner_id = -obj_id if obj_type in {"group", "page", "event"} else obj_id
        title = await self._fetch_title(owner_id, fallback=ident)
        return ResolvedVkSource(owner_id=owner_id, screen_name=ident, title=title)

    async def _fetch_title(self, owner_id: int, fallback: str = "") -> str:
        try:
            if owner_id < 0:
                resp = await self.call("groups.getById", {"group_id": abs(owner_id)})
                if isinstance(resp, dict) and resp.get("groups"):
                    return str(resp["groups"][0].get("name") or fallback or owner_id)
                if isinstance(resp, list) and resp:
                    return str(resp[0].get("name") or fallback or owner_id)
            else:
                resp = await self.call("users.get", {"user_ids": owner_id})
                if isinstance(resp, list) and resp:
                    first = resp[0].get("first_name", "")
                    last = resp[0].get("last_name", "")
                    full = f"{first} {last}".strip()
                    if full:
                        return full
        except Exception:
            pass
        return fallback or str(owner_id)

    async def fetch_wall(self, owner_id: int, count: int = 20) -> list[dict[str, Any]]:
        """Fetch latest wall posts for an owner_id."""
        bounded = max(1, min(count, 100))
        resp = await self.call(
            "wall.get",
            {
                "owner_id": owner_id,
                "count": bounded,
                "filter": "owner",
            },
        )
        if not isinstance(resp, dict):
            return []
        items = resp.get("items", [])
        return [item for item in items if isinstance(item, dict)]
