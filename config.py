"""
Конфигурация приложения.

Все параметры читаются из переменных окружения и файла .env.
Значения по умолчанию подобраны так, чтобы приложение работало "из коробки"
при наличии только GIGACHAT_AUTH_KEY.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------- GigaChat ----------
    gigachat_auth_key: str = Field(..., min_length=1)
    gigachat_oauth_url: str = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    gigachat_scope: str = "GIGACHAT_API_PERS"
    gigachat_base_url: str = "https://api.giga.chat/v1"
    gigachat_model: str = "GigaChat"
    gigachat_temperature: float = Field(0.6, ge=0.0, le=1.0)
    gigachat_max_tokens: int = Field(800, ge=1, le=4096)
    gigachat_verify_ssl: bool = True
    # За сколько секунд до реального истечения обновлять токен
    gigachat_token_ttl_buffer: int = 60

    # ---------- hh.ru ----------
    hh_api_url: str = "https://api.hh.ru/vacancies"
    hh_request_timeout: float = Field(20.0, gt=0, le=120)

    # ---------- Валидация ввода ----------
    min_query_length: int = 2
    max_query_length: int = 200
    min_resume_length: int = 50
    max_resume_length: int = 10_000
    max_per_page: int = 50

    # ---------- Rate limiting ----------
    # Окно в секундах и число запросов в окне с одного IP
    rate_limit_window: int = 3600
    rate_limit_search: int = 60
    rate_limit_generate: int = 20

    # ---------- Ретраи ----------
    retry_max_attempts: int = Field(3, ge=1, le=10)
    retry_base_delay: float = Field(0.5, ge=0, le=10)


settings = Settings()