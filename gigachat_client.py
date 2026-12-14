"""
Клиент GigaChat с кэшированием access-токена и ретраями.

Использует OpenAI-совместимый endpoint Сбера напрямую через httpx —
это даёт контроль над таймаутами, ретраями и обновлением токена.
"""

import asyncio
import logging
import time
import uuid
from typing import Any

import httpx

from config import settings
from errors import ExternalServiceError

logger = logging.getLogger("hh_ai_parser.gigachat")


class GigaChatClient:
    """Клиент с кэшем токена. Один экземпляр на процесс."""

    def __init__(self) -> None:
        self._token: str | None = None
        self._expires_at: float = 0.0
        self._token_lock = asyncio.Lock()

    # ---------- Токен ----------

    async def _fetch_token(self) -> tuple[str, float]:
        """Запрашивает новый access-токен у OAuth-эндпоинта Сбера."""
        headers = {
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "application/json",
            "RqUID": str(uuid.uuid4()),
            "Authorization": f"Bearer {settings.gigachat_auth_key}",
        }
        body = f"scope={settings.gigachat_scope}"

        try:
            async with httpx.AsyncClient(
                timeout=settings.hh_request_timeout,
                verify=settings.gigachat_verify_ssl,
            ) as client:
                resp = await client.post(
                    settings.gigachat_oauth_url,
                    content=body,
                    headers=headers,
                )
        except httpx.TimeoutException:
            raise ExternalServiceError(
                "GigaChat", "Сервис авторизации не ответил вовремя", 504
            )
        except httpx.RequestError as exc:
            raise ExternalServiceError(
                "GigaChat", f"Ошибка соединения с сервисом авторизации: {exc}", 503
            )

        if resp.status_code >= 400:
            # Не светим ключ в логах, но фиксируем факт ошибки
            logger.error(
                "GigaChat OAuth failed: status=%s body=%s",
                resp.status_code,
                resp.text[:200],
            )
            raise ExternalServiceError(
                "GigaChat",
                f"Не удалось получить токен (HTTP {resp.status_code})",
                502,
            )

        data = resp.json()
        token = data.get("access_token")
        if not token:
            raise ExternalServiceError(
                "GigaChat", "OAuth-ответ не содержит access_token", 502
            )

        # Сбер возвращает expires_at в миллисекундах Unix-времени
        expires_at_ms = data.get("expires_at")
        if isinstance(expires_at_ms, (int, float)):
            expires_at = expires_at_ms / 1000
        else:
            # На всякий случай: если поля нет, считаем токен живым 25 минут
            expires_at = time.time() + 25 * 60

        return token, expires_at

    async def _get_token(self) -> str:
        """Возвращает валидный токен, при необходимости обновляя его."""
        async with self._token_lock:
            now = time.time()
            if (
                self._token
                and now + settings.gigachat_token_ttl_buffer < self._expires_at
            ):
                return self._token

            logger.info("Запрашиваем новый access-токен GigaChat")
            token, expires_at = await self._fetch_token()
            self._token = token
            self._expires_at = expires_at
            return token

    async def _invalidate_token(self) -> None:
        async with self._token_lock:
            self._token = None
            self._expires_at = 0.0

    # ---------- Chat ----------

    async def _chat_request(self, token: str, payload: dict[str, Any]) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        async with httpx.AsyncClient(
            timeout=60.0,
            verify=settings.gigachat_verify_ssl,
        ) as client:
            return await client.post(
                f"{settings.gigachat_base_url}/chat/completions",
                json=payload,
                headers=headers,
            )

    async def chat(
        self,
        messages: list[dict[str, str]],
        *,
        model: str | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """Отправляет чат-запрос в GigaChat и возвращает текст ответа."""
        payload = {
            "model": model or settings.gigachat_model,
            "messages": messages,
            "temperature": (
                temperature if temperature is not None else settings.gigachat_temperature
            ),
            "max_tokens": max_tokens or settings.gigachat_max_tokens,
        }

        attempts = settings.retry_max_attempts
        last_error: str = "неизвестно"

        for attempt in range(attempts):
            token = await self._get_token()

            try:
                resp = await self._chat_request(token, payload)
            except httpx.TimeoutException:
                last_error = "timeout"
                if attempt < attempts - 1:
                    delay = settings.retry_base_delay * (2 ** attempt)
                    logger.warning(
                        "GigaChat chat timeout (attempt %d/%d), retry in %.1fs",
                        attempt + 1, attempts, delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise ExternalServiceError(
                    "GigaChat", "Модель не ответила вовремя", 504
                )
            except httpx.RequestError as exc:
                last_error = str(exc)
                if attempt < attempts - 1:
                    delay = settings.retry_base_delay * (2 ** attempt)
                    await asyncio.sleep(delay)
                    continue
                raise ExternalServiceError(
                    "GigaChat", f"Ошибка соединения с моделью: {exc}", 503
                )

            # Токен мог быть отозван — обновляем и повторяем один раз
            if resp.status_code == 401 and attempt == 0:
                logger.warning("GigaChat chat 401 — обновляем токен")
                await self._invalidate_token()
                continue

            # Временные ошибки — ретрай с экспоненциальной задержкой
            if resp.status_code == 429 or 500 <= resp.status_code < 600:
                last_error = f"HTTP {resp.status_code}"
                if attempt < attempts - 1:
                    delay = settings.retry_base_delay * (2 ** attempt)
                    logger.warning(
                        "GigaChat chat %s (attempt %d/%d), retry in %.1fs",
                        last_error, attempt + 1, attempts, delay,
                    )
                    await asyncio.sleep(delay)
                    continue
                raise ExternalServiceError(
                    "GigaChat",
                    f"Модель временно недоступна ({last_error})",
                    502,
                )

            if resp.status_code >= 400:
                logger.error(
                    "GigaChat chat failed: status=%s body=%s",
                    resp.status_code, resp.text[:200],
                )
                raise ExternalServiceError(
                    "GigaChat",
                    f"Ошибка генерации (HTTP {resp.status_code})",
                    502,
                )

            data = resp.json()
            try:
                return data["choices"][0]["message"]["content"]
            except (KeyError, IndexError, TypeError):
                logger.error("Unexpected GigaChat response: %s", str(data)[:300])
                raise ExternalServiceError(
                    "GigaChat", "Неожиданный формат ответа модели", 502
                )

        raise ExternalServiceError(
            "GigaChat", f"Не удалось получить ответ: {last_error}", 502
        )


# Единственный экземпляр на процесс
gigachat = GigaChatClient()