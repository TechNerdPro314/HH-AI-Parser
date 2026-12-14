import os
import uuid
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

GIGACHAT_AUTH_KEY = os.getenv("GIGACHAT_AUTH_KEY")
if not GIGACHAT_AUTH_KEY:
    raise RuntimeError("Не задан GIGACHAT_AUTH_KEY в .env")

app = FastAPI(title="HH AI Parser")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------- GigaChat: получение токена и клиент ----------

def get_gigachat_token() -> str:
    url = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    payload = "scope=GIGACHAT_API_PERS"
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "RqUID": str(uuid.uuid4()),
        "Authorization": f"Bearer {GIGACHAT_AUTH_KEY}",
    }
    response = httpx.post(url, data=payload, headers=headers, timeout=30)
    response.raise_for_status()
    return response.json()["access_token"]


def gigachat_client() -> OpenAI:
    token = get_gigachat_token()
    return OpenAI(
        api_key=token,
        base_url="https://api.giga.chat/v1",
    )


# ---------- Модели запросов ----------

class VacancySearchRequest(BaseModel):
    text: str
    area: int = 113          # 113 — Россия
    per_page: int = 20
    experience: str | None = None
    schedule: str | None = None


class GenerateLetterRequest(BaseModel):
    resume_text: str
    vacancy_id: str


# ---------- hh.ru API ----------

HH_API_URL = "https://api.hh.ru/vacancies"


@app.post("/api/vacancies")
async def search_vacancies(req: VacancySearchRequest):
    params = {
        "text": req.text,
        "area": req.area,
        "per_page": req.per_page,
        "page": 0,
    }
    if req.experience:
        params["experience"] = req.experience
    if req.schedule:
        params["schedule"] = req.schedule

    async with httpx.AsyncClient() as client:
        resp = await client.get(HH_API_URL, params=params, timeout=30)
        resp.raise_for_status()
        data = resp.json()

    items = data.get("items", [])
    result = []
    for item in items:
        snippet = item.get("snippet") or {}
        requirement = snippet.get("requirement") or ""
        responsibility = snippet.get("responsibility") or ""
        result.append({
            "id": item["id"],
            "name": item["name"],
            "employer": (item.get("employer") or {}).get("name", ""),
            "area": (item.get("area") or {}).get("name", ""),
            "salary": item.get("salary"),
            "experience": (item.get("experience") or {}).get("name", ""),
            "schedule": (item.get("schedule") or {}).get("name", ""),
            "requirement": requirement,
            "responsibility": responsibility,
        })

    return {"found": data.get("found", 0), "items": result}


# ---------- Генерация сопроводительного письма ----------

LETTER_SYSTEM_PROMPT = """Ты — карьерный консультант, который помогает студентам и выпускникам без опыта писать сопроводительные письма.

Правила:
1. Письмо должно быть персонализированным под конкретную вакансию.
2. Не используй шаблонные фразы вроде «Я коммуникабельный и ответственный».
3. Опирайся ТОЛЬКО на факты из резюме пользователя. Не выдумывай опыт, которого нет.
4. Если у пользователя не хватает навыка из требований — не скрывай это, но предложи, как честно обыграть (например, «готов быстро освоить», «есть базовое понимание»).
5. Структура: приветствие → 1 абзац о том, почему именно эта вакансия и компания → 1–2 абзаца о релевантном опыте/навыках из резюме → завершение.
6. Объём: 120–180 слов.
7. Пиши на русском языке, деловым, но живым стилем.
8. Верни ТОЛЬКО текст письма, без пояснений и заголовков."""


@app.post("/api/generate")
async def generate_letter(req: GenerateLetterRequest):
    # 1. Получаем полное описание вакансии с hh.ru
    async with httpx.AsyncClient() as client:
        resp = await client.get(f"https://api.hh.ru/vacancies/{req.vacancy_id}", timeout=30)
        resp.raise_for_status()
        vacancy = resp.json()

    vacancy_name = vacancy.get("name", "")
    employer = (vacancy.get("employer") or {}).get("name", "")
    description = vacancy.get("description", "")

    # 2. Формируем промпт
    user_prompt = f"""Резюме кандидата:
---
{req.resume_text}
---

Вакансия: {vacancy_name}
Компания: {employer}
Описание вакансии:
---
{description}
---

Напиши сопроводительное письмо под эту вакансию."""

    # 3. Вызываем GigaChat
    client = gigachat_client()
    completion = client.chat.completions.create(
        model="GigaChat",
        messages=[
            {"role": "system", "content": LETTER_SYSTEM_PROMPT},
            {"role": "user", "content": user_prompt},
        ],
        temperature=0.6,
        max_tokens=800,
    )

    letter = completion.choices[0].message.content
    return {"letter": letter}


# ---------- Раздача статики ----------

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def root():
    return {"message": "HH AI Parser API. Откройте /static/index.html"}