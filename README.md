# HH AI Parser

Сервис, который ищет вакансии на hh.ru и генерирует персонализированное сопроводительное письмо под конкретную вакансию на основе резюме пользователя.

## Для кого

Для студентов и выпускников без опыта, которым нужно не «красиво писать», а понимать, что писать и как не слить отклик.

## Как работает

1. Ищем вакансии через публичный API hh.ru.
2. Пользователь вводит текст резюме и выбирает вакансию.
3. Бэкенд берёт полное описание вакансии и отправляет резюме + описание в GigaChat.
4. GigaChat возвращает письмо, заточенное под требования вакансии и факты из резюме.

## Стек

- Python 3.10+
- FastAPI + Uvicorn
- httpx (запросы к hh.ru)
- openai (клиент для GigaChat через OpenAI-совместимый endpoint)
- HTML/CSS/JS (без сборки)

## Запуск

```bash
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# впишите свой GIGACHAT_AUTH_KEY в .env

uvicorn main:app --reload --port 8000
```

Откройте http://localhost:8000/static/index.html

## Ключи API

- **GigaChat** — [developers.sber.ru](https://developers.sber.ru)
- **hh.ru** — публичный API, ключ для базового поиска не требуется