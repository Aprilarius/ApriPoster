from __future__ import annotations

import logging

import httpx

logger = logging.getLogger(__name__)


class AIAdapter:
    """Optional OpenAI-compatible AI adapter. Disabled cleanly when api_key is empty."""

    def __init__(
        self,
        api_key: str = "",
        base_url: str = "https://api.openai.com/v1",
        model: str = "gpt-4o-mini",
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key.strip()
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._owns_client = http_client is None
        self._client = http_client or httpx.AsyncClient(timeout=30.0)

    @property
    def is_enabled(self) -> bool:
        return bool(self._api_key)

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    async def _chat(self, system_prompt: str, user_text: str) -> str | None:
        if not self.is_enabled or not user_text.strip():
            return None

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0.5,
        }
        try:
            resp = await self._client.post(
                f"{self._base_url}/chat/completions", headers=headers, json=payload
            )
            resp.raise_for_status()
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            return str(content).strip() if content else None
        except Exception as exc:
            logger.warning("AIAdapter request failed: %s", exc)
            return None

    async def rewrite(self, text: str, prompt: str | None = None) -> str | None:
        system = prompt or (
            "Перепиши пост для Telegram-канала: сделай текст живым, читаемым и лаконичным, "
            "сохранив все факты и смысл. Не добавляй выдуманных деталей."
        )
        return await self._chat(system, text)

    async def compress(self, text: str, max_chars: int = 920) -> str | None:
        system = (
            f"Сократи следующий текст для подписи к фото в Telegram так, чтобы длина была строго "
            f"не более {max_chars} символов, сохранив ключевой смысл и читаемость."
        )
        result = await self._chat(system, text)
        if result and len(result) > max_chars:
            return result[: max_chars - 1].rstrip() + "…"
        return result
