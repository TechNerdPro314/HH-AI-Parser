"""
Доменные исключения и единые обработчики ошибок.

Каждое внешнее обращение (hh.ru, GigaChat) может упасть — здесь мы
описываем типы ошибок, а в main.py превращаем их в корректные
HTTP-ответы с понятным пользователю текстом.
"""


class ExternalServiceError(Exception):
    """Ошибка при обращении к внешнему сервису (hh.ru, GigaChat)."""

    def __init__(self, service: str, message: str, status_code: int = 503):
        self.service = service
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class RateLimitExceeded(Exception):
    """Превышен лимит запросов с IP."""

    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__(f"Слишком много запросов. Повторите через {retry_after} сек.")