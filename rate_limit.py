"""
In-memory rate limiter по IP.

Реализует алгоритм скользящего окна: хранит временные метки последних
запросов ключа (IP) и не даёт превысить лимит за окно.

Ограничения MVP:
- Состояние локальное для процесса. При запуске с несколькими воркерами
  лимит считается на каждый воркер отдельно. Для строгого учёта нужен
  общий стор (Redis, Memcached).
- Память не очищается от «старых» IP. Для MVP это допустимо; в проде
  нужна периодическая чистка.
"""

import time
from collections import defaultdict, deque
from threading import Lock


class InMemoryRateLimiter:
    def __init__(self, window_seconds: int, max_requests: int):
        self.window = window_seconds
        self.max = max_requests
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, key: str) -> tuple[bool, int]:
        """
        Проверяет, можно ли пропустить запрос с данным ключом.

        Возвращает (allowed, retry_after_seconds).
        Если allowed == False, retry_after_seconds — через сколько секунд
        можно повторить.
        """
        now = time.monotonic()
        with self._lock:
            dq = self._hits[key]

            # Выбрасываем всё, что вышло за пределы окна
            while dq and now - dq[0] > self.window:
                dq.popleft()

            if len(dq) >= self.max:
                retry_after = int(self.window - (now - dq[0])) + 1
                return False, max(1, retry_after)

            dq.append(now)
            return True, 0

    def reset(self, key: str) -> None:
        """Сбросить счётчик для ключа (используется в тестах)."""
        with self._lock:
            self._hits.pop(key, None)