from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any

from src.infra.model_router import DataSensitivity, ModelRouter, TaskType

logger = logging.getLogger(__name__)


@dataclass
class LLMMessage:
    role: str
    content: str


@dataclass
class LLMResponse:
    content: str
    model: str = ""
    provider: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    finish_reason: str = ""
    raw: Any = None

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


@dataclass
class LLMConfig:
    provider: str = ""
    model: str = ""
    api_key: str = ""
    base_url: str = ""
    max_tokens: int = 4096
    temperature: float = 0.7
    timeout_seconds: float = 30.0
    max_retries: int = 2
    retry_delay_seconds: float = 1.0


PROVIDER_DEFAULTS: dict[str, dict[str, str]] = {
    "anthropic": {
        "base_url": "https://api.anthropic.com",
        "env_key": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-4-20250514",
    },
    "openai": {
        "base_url": "https://api.openai.com",
        "env_key": "OPENAI_API_KEY",
        "default_model": "gpt-4o",
    },
    "deepseek": {
        "base_url": "https://api.deepseek.com",
        "env_key": "DEEPSEEK_API_KEY",
        "default_model": "deepseek-chat",
    },
}

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class LLMClient:
    def __init__(self, config: LLMConfig | None = None) -> None:
        self._config = config or LLMConfig()
        self._router = ModelRouter()
        self._available: bool | None = None
        self._call_count: int = 0
        self._error_count: int = 0
        self._total_input_tokens: int = 0
        self._total_output_tokens: int = 0

    @classmethod
    def from_env(cls, provider: str = "", model: str = "") -> tuple[LLMConfig, LLMClient]:
        defaults = PROVIDER_DEFAULTS.get(provider, {})
        env_key = defaults.get("env_key", "")
        api_key = os.environ.get(env_key, "")
        base_url = os.environ.get(
            f"{provider.upper()}_BASE_URL",
            defaults.get("base_url", ""),
        )
        if not model:
            model = os.environ.get(f"{provider.upper()}_MODEL", defaults.get("default_model", ""))
        timeout = float(os.environ.get("LLM_TIMEOUT_SECONDS", "30"))
        max_retries = int(os.environ.get("LLM_MAX_RETRIES", "2"))
        config = LLMConfig(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            timeout_seconds=timeout,
            max_retries=max_retries,
        )
        return config, cls(config)

    def is_available(self) -> bool:
        if self._available is not None:
            return self._available
        if not self._config.api_key:
            self._available = False
            return False
        try:
            if self._config.provider == "anthropic":
                import anthropic
                self._available = True
            elif self._config.provider in ("openai", "deepseek"):
                import openai
                self._available = True
            else:
                self._available = False
        except ImportError:
            logger.warning("LLM provider %s SDK not installed", self._config.provider)
            self._available = False
        return self._available

    def get_stats(self) -> dict[str, Any]:
        return {
            "available": self.is_available(),
            "provider": self._config.provider,
            "model": self._config.model,
            "call_count": self._call_count,
            "error_count": self._error_count,
            "total_input_tokens": self._total_input_tokens,
            "total_output_tokens": self._total_output_tokens,
        }

    def chat(
        self,
        messages: list[LLMMessage],
        system: str = "",
        max_tokens: int = 0,
        temperature: float = -1.0,
        task_type: TaskType | None = None,
        data_sensitivity: DataSensitivity = DataSensitivity.MEDIUM,
    ) -> LLMResponse:
        if not self.is_available():
            return LLMResponse(
                content="",
                model="unavailable",
                provider="none",
                finish_reason="no_api_key",
            )

        mt = max_tokens or self._config.max_tokens
        temp = temperature if temperature >= 0 else self._config.temperature

        if task_type and not self._config.model:
            decision = self._router.route(task_type, data_sensitivity)
            model = decision.model
            provider = decision.provider
        else:
            model = self._config.model
            provider = self._config.provider

        last_error: Exception | None = None
        for attempt in range(self._config.max_retries + 1):
            try:
                self._call_count += 1
                if provider == "anthropic":
                    response = self._call_anthropic(messages, system, model, mt, temp)
                elif provider in ("openai", "deepseek"):
                    response = self._call_openai_compatible(messages, system, model, mt, temp, provider)
                else:
                    return LLMResponse(content="", model=model, provider=provider, finish_reason="unsupported_provider")

                self._total_input_tokens += response.input_tokens
                self._total_output_tokens += response.output_tokens
                return response

            except Exception as e:
                last_error = e
                self._error_count += 1
                should_retry = self._is_retryable_error(e)

                if should_retry and attempt < self._config.max_retries:
                    delay = self._config.retry_delay_seconds * (2 ** attempt)
                    logger.warning(
                        "LLM call failed (attempt %d/%d), retrying in %.1fs: %s",
                        attempt + 1, self._config.max_retries + 1, delay, str(e)[:200],
                    )
                    time.sleep(delay)
                else:
                    logger.error("LLM call failed after %d attempts: %s", attempt + 1, str(e)[:200])

        return LLMResponse(
            content="",
            model=model,
            provider=provider,
            finish_reason=f"error: {last_error}",
        )

    def _is_retryable_error(self, error: Exception) -> bool:
        error_str = str(error).lower()
        if any(code in error_str for code in ("429", "rate_limit", "too many requests")):
            return True
        if any(code in error_str for code in ("500", "502", "503", "504", "server error", "overloaded")):
            return True
        if "timeout" in error_str or "timed out" in error_str:
            return True
        if "connection" in error_str:
            return True
        return False

    def _call_anthropic(
        self,
        messages: list[LLMMessage],
        system: str,
        model: str,
        max_tokens: int,
        temperature: float,
    ) -> LLMResponse:
        import anthropic

        client = anthropic.Anthropic(
            api_key=self._config.api_key,
            timeout=self._config.timeout_seconds,
        )
        api_messages = [{"role": m.role, "content": m.content} for m in messages]

        kwargs: dict[str, Any] = {
            "model": model or "claude-sonnet-4-20250514",
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": api_messages,
        }
        if system:
            kwargs["system"] = system

        response = client.messages.create(**kwargs)

        content = ""
        if response.content:
            content = "".join(
                block.text for block in response.content
                if hasattr(block, "text")
            )

        usage = response.usage or None
        input_tokens = usage.input_tokens if usage else 0
        output_tokens = usage.output_tokens if usage else 0

        return LLMResponse(
            content=content,
            model=response.model,
            provider="anthropic",
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=response.stop_reason or "",
            raw=response,
        )

    def _call_openai_compatible(
        self,
        messages: list[LLMMessage],
        system: str,
        model: str,
        max_tokens: int,
        temperature: float,
        provider: str,
    ) -> LLMResponse:
        from openai import OpenAI

        base_url = self._config.base_url
        if provider == "deepseek" and not base_url:
            base_url = "https://api.deepseek.com"

        default_model = "gpt-4o" if provider == "openai" else "deepseek-chat"
        client = OpenAI(
            api_key=self._config.api_key,
            base_url=base_url or None,
            timeout=self._config.timeout_seconds,
        )

        api_messages: list[dict[str, str]] = []
        if system:
            api_messages.append({"role": "system", "content": system})
        for m in messages:
            api_messages.append({"role": m.role, "content": m.content})

        response = client.chat.completions.create(
            model=model or default_model,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=api_messages,
        )

        choice = response.choices[0] if response.choices else None
        content = choice.message.content if choice and choice.message else ""

        usage = response.usage
        input_tokens = usage.prompt_tokens if usage else 0
        output_tokens = usage.completion_tokens if usage else 0

        return LLMResponse(
            content=content,
            model=response.model,
            provider=provider,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            finish_reason=choice.finish_reason if choice else "",
            raw=response,
        )

    def chat_json(
        self,
        messages: list[LLMMessage],
        system: str = "",
        max_tokens: int = 0,
        temperature: float = -1.0,
        task_type: TaskType | None = None,
    ) -> dict[str, Any]:
        response = self.chat(
            messages, system=system, max_tokens=max_tokens,
            temperature=temperature, task_type=task_type,
        )
        if not response.content:
            return {}
        try:
            text = response.content.strip()
            if text.startswith("```"):
                first_newline = text.index("\n") if "\n" in text else len(text)
                text = text[first_newline + 1:]
                if text.endswith("```"):
                    text = text[:-3]
                text = text.strip()
            return json.loads(text)
        except json.JSONDecodeError:
            return {"raw_response": response.content}


_default_client: LLMClient | None = None


def get_default_llm_client() -> LLMClient:
    global _default_client
    if _default_client is not None:
        return _default_client
    provider = os.environ.get("LLM_PROVIDER", "anthropic")
    _, client = LLMClient.from_env(provider)
    _default_client = client
    return _default_client


def configure_llm(provider: str, api_key: str, model: str = "", base_url: str = "") -> LLMClient:
    global _default_client
    config = LLMConfig(
        provider=provider,
        model=model,
        api_key=api_key,
        base_url=base_url,
    )
    _default_client = LLMClient(config)
    return _default_client
