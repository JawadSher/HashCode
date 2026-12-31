"""Typed, provider-independent model and agent configuration.

The legacy :class:`coding_agent.llm.LLMClient` remains callable, but new
LangChain-backed agent construction uses these settings.  Provider-specific
details (such as environment variable names or constructor fields) live in
:mod:`coding_agent.model_providers`; this module only knows about generic model
settings and defaults read from the existing HashCode configuration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import config

DEFAULT_PROVIDER = "groq"
DEFAULT_TEMPERATURE = 0.2
DEFAULT_MAX_TOKENS = 2048
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY = 1.0
DEFAULT_MAX_STREAM_CHARS = 16000
DEFAULT_MAX_STREAM_CHUNK_CHARS = 1000


def _validate_positive_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive integer.")
    return value


def _validate_non_negative_int(name: str, value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer.")
    return value


def _validate_non_negative_float(name: str, value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number.")
    number = float(value)
    if number < 0:
        raise ValueError(f"{name} must be non-negative.")
    return number


@dataclass(frozen=True)
class ModelSettings:
    """Provider-neutral chat-model settings.

    ``api_key`` is never included in ``repr`` or :meth:`safe_summary` so
    logging a settings object cannot leak credentials.
    """

    provider: str = DEFAULT_PROVIDER
    model: str = ""
    api_key: str | None = field(default=None, repr=False)
    temperature: float = DEFAULT_TEMPERATURE
    max_tokens: int = DEFAULT_MAX_TOKENS
    request_timeout: float | None = None
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY
    streaming: bool = True
    hide_reasoning: bool = True
    max_stream_chars: int = DEFAULT_MAX_STREAM_CHARS
    max_stream_chunk_chars: int = DEFAULT_MAX_STREAM_CHUNK_CHARS

    def __post_init__(self) -> None:
        provider = str(self.provider or "").strip().lower()
        if not provider:
            raise ValueError("model provider must be non-empty.")
        model = str(self.model or "").strip()
        if not model and provider == DEFAULT_PROVIDER:
            model = str(getattr(config, "GROQ_MODEL", "") or "").strip()
        if not model:
            raise ValueError(f"model is required for provider {provider!r}.")

        api_key = self.api_key
        if api_key is not None:
            api_key = str(api_key).strip() or None

        temperature = _validate_non_negative_float("temperature", self.temperature)
        if temperature > 2.0:
            raise ValueError("temperature must be between 0 and 2.")

        max_tokens = _validate_positive_int("max_tokens", self.max_tokens)
        max_retries = _validate_non_negative_int("max_retries", self.max_retries)
        retry_base_delay = _validate_non_negative_float(
            "retry_base_delay", self.retry_base_delay
        )
        max_stream_chars = _validate_non_negative_int(
            "max_stream_chars", self.max_stream_chars
        )
        max_stream_chunk_chars = _validate_positive_int(
            "max_stream_chunk_chars", self.max_stream_chunk_chars
        )
        request_timeout = self.request_timeout
        if request_timeout is not None:
            if isinstance(request_timeout, bool) or not isinstance(
                request_timeout, (int, float)
            ):
                raise ValueError("request_timeout must be a positive number or None.")
            request_timeout = float(request_timeout)
            if request_timeout <= 0:
                raise ValueError("request_timeout must be positive when provided.")
        if not isinstance(self.streaming, bool):
            raise TypeError("streaming must be a bool.")
        if not isinstance(self.hide_reasoning, bool):
            raise TypeError("hide_reasoning must be a bool.")

        object.__setattr__(self, "provider", provider)
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "api_key", api_key)
        object.__setattr__(self, "temperature", temperature)
        object.__setattr__(self, "max_tokens", max_tokens)
        object.__setattr__(self, "max_retries", max_retries)
        object.__setattr__(self, "retry_base_delay", retry_base_delay)
        object.__setattr__(self, "max_stream_chars", max_stream_chars)
        object.__setattr__(self, "max_stream_chunk_chars", max_stream_chunk_chars)
        object.__setattr__(self, "request_timeout", request_timeout)

    @classmethod
    def from_environment(
        cls,
        *,
        provider: str | None = None,
        model: str | None = None,
        **overrides: Any,
    ) -> "ModelSettings":
        """Build settings from existing HashCode configuration.

        The default provider/model/credentials come from the existing
        ``LLM_PROVIDER`` / ``GROQ_MODEL`` / ``GROQ_API_KEY`` configuration.
        Explicit keyword overrides are validated like any other settings.
        """
        provider_name = str(
            provider
            if provider is not None
            else getattr(config, "LLM_PROVIDER", DEFAULT_PROVIDER)
            or DEFAULT_PROVIDER
        ).strip().lower()
        if model is None and provider_name == DEFAULT_PROVIDER:
            model = getattr(config, "GROQ_MODEL", "")

        values: dict[str, Any] = {
            "provider": provider_name,
            "model": model or "",
            "api_key": getattr(config, "GROQ_API_KEY", None)
            if provider_name == DEFAULT_PROVIDER
            else None,
            "temperature": DEFAULT_TEMPERATURE,
            "max_tokens": DEFAULT_MAX_TOKENS,
            "request_timeout": None,
            "max_retries": getattr(config, "LLM_MAX_RETRIES", DEFAULT_MAX_RETRIES),
            "retry_base_delay": getattr(
                config, "LLM_RETRY_BASE_DELAY", DEFAULT_RETRY_BASE_DELAY
            ),
            "streaming": True,
            "hide_reasoning": True,
            "max_stream_chars": DEFAULT_MAX_STREAM_CHARS,
            "max_stream_chunk_chars": DEFAULT_MAX_STREAM_CHUNK_CHARS,
        }
        values.update(overrides)
        return cls(**values)

    def safe_summary(self) -> dict[str, Any]:
        """Return non-secret metadata suitable for logs and diagnostics."""
        return {
            "provider": self.provider,
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "request_timeout": self.request_timeout,
            "max_retries": self.max_retries,
            "retry_base_delay": self.retry_base_delay,
            "streaming": self.streaming,
            "hide_reasoning": self.hide_reasoning,
            "max_stream_chars": self.max_stream_chars,
            "max_stream_chunk_chars": self.max_stream_chunk_chars,
        }


@dataclass(frozen=True)
class AgentConfig:
    """Settings for constructing the LangChain agent boundary."""

    model: ModelSettings = field(default_factory=ModelSettings.from_environment)
    agent_mode: str = "build"
    project_instructions: str = ""
    stream_visible: bool = False
    name: str = "hashcode_agent"
    recursion_limit: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.model, ModelSettings):
            raise TypeError("model must be a ModelSettings instance.")
        from .modes import normalize_mode

        mode = normalize_mode(self.agent_mode)
        name = str(self.name or "").strip() or "hashcode_agent"
        instructions = (
            self.project_instructions
            if isinstance(self.project_instructions, str)
            else str(self.project_instructions or "")
        )
        if not isinstance(self.stream_visible, bool):
            raise TypeError("stream_visible must be a bool.")
        recursion_limit = self.recursion_limit
        if recursion_limit is not None:
            recursion_limit = _validate_positive_int("recursion_limit", recursion_limit)
        object.__setattr__(self, "agent_mode", mode)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "project_instructions", instructions)
        object.__setattr__(self, "recursion_limit", recursion_limit)

    @classmethod
    def from_environment(
        cls,
        *,
        model: ModelSettings | None = None,
        provider: str | None = None,
        model_name: str | None = None,
        agent_mode: str | None = None,
        project_instructions: str = "",
        stream_visible: bool = False,
        name: str = "hashcode_agent",
        recursion_limit: int | None = None,
        **model_overrides: Any,
    ) -> "AgentConfig":
        settings = model or ModelSettings.from_environment(
            provider=provider, model=model_name, **model_overrides
        )
        resolved_mode = (
            agent_mode
            if agent_mode is not None
            else getattr(config, "AGENT_MODE", "build")
        )
        return cls(
            model=settings,
            agent_mode=resolved_mode,
            project_instructions=project_instructions,
            stream_visible=stream_visible,
            name=name,
            recursion_limit=recursion_limit,
        )

    def safe_summary(self) -> dict[str, Any]:
        """Return non-secret agent construction metadata."""
        return {
            "name": self.name,
            "agent_mode": self.agent_mode,
            "stream_visible": self.stream_visible,
            "recursion_limit": self.recursion_limit,
            "model": self.model.safe_summary(),
        }


__all__ = [
    "AgentConfig",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_MAX_STREAM_CHARS",
    "DEFAULT_MAX_STREAM_CHUNK_CHARS",
    "DEFAULT_MAX_TOKENS",
    "DEFAULT_PROVIDER",
    "DEFAULT_RETRY_BASE_DELAY",
    "DEFAULT_TEMPERATURE",
    "ModelSettings",
]
