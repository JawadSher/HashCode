"""Provider-neutral chat-model construction and the Groq adapter.

Only this module knows how to turn :class:`ModelSettings` into a concrete
LangChain chat model for a given provider.  The agent factory and runtime
configuration do not branch on provider-specific details, so additional
providers can be registered without changing the agent factory.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

from . import config
from .model_config import ModelSettings


class ChatModelProvider(Protocol):
    """Adapter that constructs a LangChain chat model for one provider."""

    name: str

    def create_chat_model(self, settings: ModelSettings) -> Any:
        """Return a configured LangChain ``BaseChatModel``."""


class GroqModelProvider:
    """LangChain Groq adapter using the existing HashCode Groq settings."""

    name = "groq"

    @staticmethod
    def _resolve_api_key(settings: ModelSettings) -> str | None:
        return settings.api_key or getattr(config, "GROQ_API_KEY", None)

    def create_chat_model(self, settings: ModelSettings) -> Any:
        api_key = self._resolve_api_key(settings)
        if not api_key:
            raise ValueError(
                "GROQ_API_KEY is not configured. Run 'hashcode setup' "
                "or set it in your .env file."
            )

        from langchain_groq import ChatGroq

        kwargs: dict[str, Any] = {
            "model": settings.model,
            "api_key": api_key,
            "temperature": settings.temperature,
            "max_tokens": settings.max_tokens,
            # Retries are owned by the factory's supported middleware so the
            # existing HashCode retry settings/events apply uniformly.
            "max_retries": 0,
            "streaming": settings.streaming,
        }
        if settings.request_timeout is not None:
            kwargs["request_timeout"] = settings.request_timeout
        if settings.hide_reasoning:
            # Never request or surface provider-private reasoning content.
            kwargs["reasoning_format"] = "hidden"
        return ChatGroq(**kwargs)


ModelFactory = Callable[[ModelSettings], Any]
_PROVIDER_REGISTRY: dict[str, ModelFactory] = {
    "groq": GroqModelProvider().create_chat_model,
}


def register_model_provider(
    provider: str | ChatModelProvider,
    factory: ModelFactory | None = None,
) -> None:
    """Register a provider adapter by name or provider object.

    Passing a provider object uses its ``name`` and ``create_chat_model``
    method.  Passing a name requires a callable taking :class:`ModelSettings`
    and returning a LangChain chat model.
    """
    if isinstance(provider, str):
        key = str(provider).strip().lower()
        builder = factory
    else:
        key = str(getattr(provider, "name", "") or "").strip().lower()
        builder = getattr(provider, "create_chat_model", None)
    if not key:
        raise ValueError("model provider name must be non-empty.")
    if not callable(builder):
        raise TypeError("model provider requires a callable create_chat_model.")
    _PROVIDER_REGISTRY[key] = builder


def unregister_model_provider(provider: str) -> None:
    """Remove a registered non-builtin provider (primarily for tests)."""
    key = str(provider or "").strip().lower()
    if key and key != "groq":
        _PROVIDER_REGISTRY.pop(key, None)


def available_model_providers() -> tuple[str, ...]:
    """Return registered provider names in sorted order."""
    return tuple(sorted(_PROVIDER_REGISTRY))


def get_model_provider(provider: str) -> ModelFactory:
    key = str(provider or "").strip().lower()
    factory = _PROVIDER_REGISTRY.get(key)
    if factory is None:
        available = ", ".join(available_model_providers()) or "none"
        raise ValueError(
            f"Unsupported model provider: {provider!r}. "
            f"Registered providers: {available}."
        )
    return factory


def create_chat_model(
    settings: ModelSettings,
    *,
    model: Any | None = None,
) -> Any:
    """Create the configured chat model, or return an injected model.

    Passing ``model`` is the deterministic injection seam used by tests and
    by callers that provide an already-configured ``BaseChatModel``.  In that
    case no provider credentials or environment settings are required.
    """
    if not isinstance(settings, ModelSettings):
        raise TypeError("settings must be a ModelSettings instance.")
    if model is not None:
        return model
    factory = get_model_provider(settings.provider)
    created = factory(settings)
    if created is None:
        raise ValueError(
            f"Model provider {settings.provider!r} returned no chat model."
        )
    return created


__all__ = [
    "ChatModelProvider",
    "GroqModelProvider",
    "available_model_providers",
    "create_chat_model",
    "get_model_provider",
    "register_model_provider",
    "unregister_model_provider",
]
