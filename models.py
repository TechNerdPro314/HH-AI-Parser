"""
Pydantic-модели запросов и системный промпт.

Здесь же — вся валидация ввода: длина, допустимые значения фильтров,
формат идентификаторов. Ошибки валидации автоматически превращаются
FastAPI в HTTP 422.
"""

from pydantic import BaseModel, Field, field_validator

from config import settings


# Допустимые значения фильтров hh.ru
_ALLOWED_EXPERIENCE = {"noExperience", "between1And3", "between3And6", "moreThan6"}
_ALLOWED_SCHEDULE = {"fullDay", "shift", "flexible", "remote", "flyInFlyOut"}


class VacancySearchRequest(BaseModel):
    text: str = Field(
        ...,
        min_length=settings.min_query_length,
        max_length=settings.max_query_length,
    )
    area: int = Field(113, ge=1, le=9999)
    per_page: int = Field(20, ge=1, le=settings.max_per_page)
    experience: str | None = None
    schedule: str | None = None

    @field_validator("text")
    @classmethod
    def strip_text(cls, v: str) -> str:
        v = v.strip()
        if len(v) < settings.min_query_length:
            raise ValueError(
                f"Поисковый запрос должен быть не короче {settings.min_query_length} символов"
            )
        return v

    @field_validator("experience")
    @classmethod
    def check_experience(cls, v: str | None) -> str | None:
        if v is not None and v not in _ALLOWED_EXPERIENCE:
            raise ValueError("Недопустимое значение фильтра experience")
        return v

    @field_validator("schedule")
    @classmethod
    def check_schedule(cls, v: str | None) -> str | None:
        if v is not None and v not in _ALLOWED_SCHEDULE:
            raise ValueError("Недопустимое значение фильтра schedule")
        return v


class GenerateLetterRequest(BaseModel):
    resume_text: str = Field(
        ...,
        min_length=settings.min_resume_length,
        max_length=settings.max_resume_length,
    )
    vacancy_id: str = Field(..., min_length=1, max_length=50)

    @field_validator("resume_text")
    @classmethod
    def strip_resume(cls, v: str) -> str:
        v = v.strip()
        if len(v) < settings.min_resume_length:
            raise ValueError(
                f"Резюме слишком короткое (минимум {settings.min_resume_length} символов). "
                "Опишите навыки, проекты и образование подробнее."
            )
        return v

    @field_validator("vacancy_id")
    @classmethod
    def check_vacancy_id(cls, v: str) -> str:
        v = v.strip()
        if not v.isdigit():
            raise ValueError("ID вакансии должен состоять только из цифр")
        return v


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