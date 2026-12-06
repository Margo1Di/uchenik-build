"""Текст ошибки нейросети. Ключ в него не попадает, повторный платный вызов не делается."""

from __future__ import annotations


class ProviderError(Exception):
    def __init__(self, status: int, code: str, text: str):
        super().__init__(text)
        self.status = status
        self.code = code
        self.text = text


def explain(exc: BaseException) -> ProviderError:
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__
    if isinstance(exc, (TimeoutError, ConnectionError)) or "Timeout" in name:
        return ProviderError(503, "TIMEOUT", "Нейросеть не ответила вовремя. Повтори чуть позже.")
    if status == 401 or name == "AuthenticationError":
        return ProviderError(401, "AUTH_REQUIRED", "Ключ не подошёл. Проверь его в настройках. Он остался на компьютере.")
    if status == 429 or name == "RateLimitError":
        return ProviderError(429, "RATE_LIMIT", "Слишком часто. Подожди и повтори. Сам повторно не вызываю.")
    if status in {500, 502, 503} or name in {"InternalServerError", "APIConnectionError"}:
        return ProviderError(503, "PROVIDER_UNAVAILABLE", "Нейросеть сейчас недоступна. Повтори позже.")
    return ProviderError(503, "PROVIDER_UNAVAILABLE", "Не получилось спросить. Ключ остался у тебя на компьютере.")
