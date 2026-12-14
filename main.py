"""
Точка входа FastAPI-приложения.

Здесь только маршрутизация, rate limiting и превращение доменных
исключений в HTTP-ответы. Вся работа с внешними API — в hh_client.py
и gigachat_client.py.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from config import settings
from errors import ExternalServiceError, RateLimitExceeded
from gigachat_client import gigachat
from hh_client import get_vacancy as hh_get_vacancy
from hh_client import search_vacancies as hh_search
from models import GenerateLetterRequest, LETTER_SYSTEM_PROMPT, VacancySearchRequest
from rate_limit import InMemoryRateLimiter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("hh_ai_parser")

app = FastAPI(title="HH AI Parser")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)


# ---------- Rate limiter ----------

search_limiter = InMemoryRateLimiter(
    window_seconds=settings.rate_limit_window,
    max_requests=settings.rate_limit_search,
)
generate_limiter = InMemoryRateLimiter(
    window_seconds=settings.rate_limit_window,
    max_requests=settings.rate_limit_generate,
)


def get_client_ip(request: Request) -> str:
    """Определяем IP клиента. Учитываем X-Forwarded-For от прокси."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


# ---------- Обработчики ошибок ----------


@app.exception_handler(ExternalServiceError)
async def _handle_external_error(request: Request, exc: ExternalServiceError):
    logger.warning(
        "Внешний сервис %s вернул ошибку: %s", exc.service, exc.message
    )
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "detail": exc.message,
            "service": exc.service,
        },
    )


@app.exception_handler(RateLimitExceeded)
async def _handle_rate_limit(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={
            "detail": f"Слишком много запросов. Попробуйте через {exc.retry_after} сек.",
        },
        headers={"Retry-After": str(exc.retry_after)},
    )


@app.exception_handler(RequestValidationError)
async def _handle_validation_error(request: Request, exc: RequestValidationError):
    # Превращаем pydantic-ошибки в читабельный текст
    messages = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", []))
        msg = err.get("msg", "ошибка валидации")
        messages.append(f"{loc}: {msg}")
    return JSONResponse(
        status_code=422,
        content={
            "detail": "; ".join(messages) if messages else "Некорректный запрос",
        },
    )


# ---------- Эндпоинты ----------


@app.post("/api/vacancies")
async def search_vacancies(req: VacancySearchRequest, request: Request):
    ip = get_client_ip(request)
    allowed, retry_after = search_limiter.check(ip)
    if not allowed:
        logger.info("Rate limit (search) для IP %s, retry after %s", ip, retry_after)
        raise RateLimitExceeded(retry_after)

    data = await hh_search(
        text=req.text,
        area=req.area,
        per_page=req.per_page,
        experience=req.experience,
        schedule=req.schedule,
    )

    items = []
    for item in data.get("items", []):
        snippet = item.get("snippet") or {}
        items.append(
            {
                "id": item["id"],
                "name": item["name"],
                "employer": (item.get("employer") or {}).get("name", ""),
                "area": (item.get("area") or {}).get("name", ""),
                "salary": item.get("salary"),
                "experience": (item.get("experience") or {}).get("name", ""),
                "schedule": (item.get("schedule") or {}).get("name", ""),
                "requirement": snippet.get("requirement") or "",
                "responsibility": snippet.get("responsibility") or "",
            }
        )

    return {"found": data.get("found", 0), "items": items}


@app.post("/api/generate")
async def generate_letter(req: GenerateLetterRequest, request: Request):
    ip = get_client_ip(request)
    allowed, retry_after = generate_limiter.check(ip)
    if not allowed:
        logger.info("Rate limit (generate) для IP %s, retry after %s", ip, retry_after)
        raise RateLimitExceeded(retry_after)

    vacancy = await hh_get_vacancy(req.vacancy_id)

    vacancy_name = vacancy.get("name", "")
    employer = (vacancy.get("employer") or {}).get("name", "")
    description = vacancy.get("description", "")

    user_prompt = (
        f"Резюме кандидата:\n---\n{req.resume_text}\n---\n\n"
        f"Вакансия: {vacancy_name}\n"
        f"Компания: {employer}\n"
        f"Описание вакансии:\n---\n{description}\n---\n\n"
        f"Напиши сопроводительное письмо под эту вакансию."
    )

    letter = await gigachat.chat(
        messages=[
            {"role": "system", "content": LETTER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ]
    )

    return {"letter": letter}


# ---------- Статика ----------


app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    return {
        "message": "HH AI Parser API. Откройте /static/index.html",
        "docs": "/docs",
    }


@app.get("/healthz")
async def healthz():
    """Простой health-check для мониторинга/деплоя."""
    return {"status": "ok"}