"""Shared bounded fallback for external AI requests.

Providers return validated task results. Raw provider errors and credentials never
appear in API responses or logs from this module.
"""

import os
from dataclasses import dataclass
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


class ProviderFailure(Exception):
    """One provider could not return a valid result for this request."""


class ProvidersExhausted(Exception):
    def __init__(self, *, attempted: tuple[str, ...]):
        self.attempted = attempted
        super().__init__("Configured AI providers could not complete the request.")


@dataclass(frozen=True)
class ProviderAttempt(Generic[T]):
    name: str
    configured: bool
    invoke: Callable[[], T]


def resolve_provider(attempts: list[ProviderAttempt[T]]) -> tuple[str, T]:
    preferred = os.getenv("AI_PROVIDER", "groq").strip().lower()
    if preferred in {"gemini", "groq"}:
        attempts = sorted(attempts, key=lambda item: item.name != preferred)

    tried: list[str] = []
    for attempt in attempts:
        if not attempt.configured:
            continue
        tried.append(attempt.name)
        try:
            return attempt.name, attempt.invoke()
        except ProviderFailure:
            continue
    raise ProvidersExhausted(attempted=tuple(tried))
