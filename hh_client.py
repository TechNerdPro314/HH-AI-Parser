"""
Клиент hh.ru API с ретраями и таймаутами.

hh.ru — публичный API без авторизации, но с ограничениями по частоте.
При 429/5xx имеет смысл повторить запрос с задержкой; при 4xx
(кроме 429) — сразу вернуть ошибку, ретрай ничего не изменит.
"""

import asyncio
import logging

import httpx

from config import settings
from errors import ExternalServiceError

logger = logging.getLogger("hh_ai_parser.hh")

# Статусы, при которых имеет смысл повторить запрос
_RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


async def _request_with_retry(
    method: str,
    url: str,
    **kwargs,
) -> httpx.Response:
    attempts = settings.retry_max_attempts
    last_error = "неизвестно"

    for attempt in range(attempts):
        try:
            async with httpx.AsyncClient(timeout=settings.hh_request_timeout) as client:
                resp = await client.request(method, url, **kwargs)
        except httpx.TimeoutException:
            last_error = "timeout"
            if attempt < attempts - 1:
                delay = settings.retry_base_delay * (2 ** attempt)
                logger.warning(
                    "hh.ru timeout (attempt %d/%d), retry in %.1fs",
                    attempt + 1, attempts, delay,
                )
                await asyncio.sleep(delay)
                continue
            raise ExternalServiceError(
                "hh.ru", "Сервис не ответил вовремя", 504
            )
        except httpx.RequestError as exc:
            last_error = str(exc)
            if attempt < attempts - 1:
                delay = settings.retry_base_delay * (2 ** attempt)
                await asyncio.sleep(delay)
                continue
            raise ExternalServiceError(
                "hh.ru", f"Ошибка соединения: {exc}", 503
            )

        if resp.status_code in _RETRYABLE_STATUSES:
            last_error = f"HTTP {resp.status_code}"
            if attempt < attempts - 1:
                # Уважаем Retry-After, если он есть
                retry_after_hdr = resp.headers.get("Retry-After")
                if retry_after_hdr and retry_after_hdr.isdigit():
                    delay = min(int(retry_after_hdr), 10)
                else:
                    delay = settings.retry_base_delay * (2 ** attempt)
                logger.warning(
                    "hh.ru %s (attempt %d/%d), retry in %.1fs",
                    last_error, attempt + 1, attempts, delay,
                )
                await asyncio.sleep(delay)
                continue
            if resp.status_code == 429:
                raise ExternalServiceError(
                    "hh.ru",
                    "hh.ru временно ограничил частоту запросов. Попробуйте позже.",
                    503,
                )
            raise ExternalServiceError(
                "hh.ru", f"Сервис временно недоступен ({last_error})", 503
            )

        if resp.status_code == 403:
            # У hh.ru 403 иногда означает превышение лимита
            raise ExternalServiceError(
                "hh.ru",
                "hh.ru отклонил запрос (возможно, превышен лимит). Попробуйте позже.",
                503,
            )

        if resp.status_code >= 400:
            logger.error(
                "hh.ru unexpected error: status=%s url=%s",
                resp.status_code, url,
            )
            raise ExternalServiceError(
                "hh.ru", f"Ошибка запроса к hh.ru (HTTP {resp.status_code})", 502
            )

        return resp

    raise ExternalServiceError(
        "hh.ru", f"Не удалось выполнить запрос: {last_error}", 503
    )


async def search_vacancies(
    text: str,
    area: int,
    per_page: int,
    experience: str | None = None,
    schedule: str | None = None,
) -> dict:
    """Поиск вакансий с фильтрами."""
    params: dict = {
        "text": text,
        "area": area,
        "per_page": per_page,
        "page": 0,
    }
    if experience:
        params["experience"] = experience
    if schedule:
        params["schedule"] = schedule

    resp = await _request_with_retry("GET", settings.hh_api_url, params=params)
    return resp.json()


async def get_vacancy(vacancy_id: str) -> dict:
    """Полное описание вакансии по ID."""
    url = f"https://api.hh.ru/vacancies/{vacancy_id}"
    resp = await _request_with_retry("GET", url)
    return resp.json()