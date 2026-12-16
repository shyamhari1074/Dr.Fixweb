"""LLM provider abstraction — structured output, timeouts, fallback chain."""

from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from bughunter.models import LLMConfig, LLMProviderConfig

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Abstract base class for LLM providers."""

    @abstractmethod
    async def complete_json(
        self, role: str, messages: list[dict[str, str]], schema: type[T]
    ) -> T:
        """Complete a chat request with structured JSON output."""
        pass

    @abstractmethod
    def get_model_id(self) -> str:
        """Return the model identifier for logging."""
        pass


class OpenAICompatibleProvider(LLMProvider):
    """OpenAI-compatible provider (OpenAI, OpenRouter, Ollama, Gemini OpenAI-compat)."""

    def __init__(self, config: LLMProviderConfig) -> None:
        self.config = config
        self._client = None
        self._init_client()

    def _init_client(self) -> None:
        from openai import AsyncOpenAI

        api_key = os.getenv(self.config.api_key_env, "")
        if not api_key and self.config.api_key_env:
            logger.warning("API key env var %s not set", self.config.api_key_env)

        self._client = AsyncOpenAI(
            base_url=self.config.base_url,
            api_key=api_key or "dummy",  # Some local servers don't need a key
            timeout=self.config.timeout_s,
            max_retries=0,  # We handle retries ourselves
        )

    def get_model_id(self) -> str:
        return f"{self.config.provider}:{self.config.model}"

    async def complete_json(
        self, role: str, messages: list[dict[str, str]], schema: type[T]
    ) -> T:
        """Complete with structured output via response_format."""
        schema_json = schema.model_json_schema()

        # Try native JSON schema first
        for attempt in range(2):
            try:
                response = await self._client.chat.completions.create(
                    model=self.config.model,
                    messages=[
                        {"role": "system", "content": messages[0]["content"]} if messages[0]["role"] == "system" else {"role": "user", "content": messages[0]["content"]},
                        *[{"role": m["role"], "content": m["content"]} for m in messages[1:]],
                    ],
                    temperature=self.config.temperature,
                    response_format={"type": "json_schema", "json_schema": {"name": schema.__name__, "schema": schema_json}},
                )
                content = response.choices[0].message.content
                if content:
                    return schema.model_validate_json(content)
            except Exception as e:
                if attempt == 0:
                    logger.debug("Native JSON schema failed, trying JSON mode: %s", e)
                    continue
                raise

        # Fallback: JSON mode
        try:
            response = await self._client.chat.completions.create(
                model=self.config.model,
                messages=[
                    {"role": "system", "content": messages[0]["content"]} if messages[0]["role"] == "system" else {"role": "user", "content": messages[0]["content"]},
                    *[{"role": m["role"], "content": m["content"]} for m in messages[1:]],
                ],
                temperature=self.config.temperature,
                response_format={"type": "json_object"},
            )
            content = response.choices[0].message.content
            if content:
                return schema.model_validate_json(content)
        except Exception as e:
            logger.warning("JSON mode failed: %s", e)

        # Final fallback: JSON-only prompt + validation + one repair
        return await self._complete_with_repair(messages, schema)

    async def _complete_with_repair(
        self, messages: list[dict[str, str]], schema: type[T]
    ) -> T:
        """JSON-only prompt with one repair attempt."""
        repair_prompt = (
            "\n\nIMPORTANT: Return ONLY valid JSON matching this schema:\n"
            f"{json.dumps(schema.model_json_schema(), indent=2)}"
        )

        for attempt in range(2):
            try:
                msgs = messages.copy()
                if attempt == 1:
                    msgs[-1]["content"] += repair_prompt

                response = await self._client.chat.completions.create(
                    model=self.config.model,
                    messages=msgs,
                    temperature=self.config.temperature,
                )
                content = response.choices[0].message.content
                if content:
                    # Strip markdown fences
                    content = content.strip()
                    if content.startswith("```"):
                        lines = content.split("\n")
                        content = "\n".join(lines[1:-1]) if len(lines) > 2 else content
                    return schema.model_validate_json(content)
            except (json.JSONDecodeError, ValidationError) as e:
                if attempt == 0:
                    logger.debug("JSON parse/validation failed, attempting repair: %s", e)
                    continue
                raise

        raise ValueError("Failed to get valid JSON from LLM after all attempts")


class GeminiProvider(LLMProvider):
    """Native Gemini provider (google-genai SDK)."""

    def __init__(self, config: LLMProviderConfig) -> None:
        self.config = config
        self._client = None
        self._init_client()

    def _init_client(self) -> None:
        from google import genai

        api_key = os.getenv(self.config.api_key_env, "")
        if not api_key:
            logger.warning("API key env var %s not set", self.config.api_key_env)

        self._client = genai.Client(api_key=api_key)

    def get_model_id(self) -> str:
        return f"gemini:{self.config.model}"

    async def complete_json(
        self, role: str, messages: list[dict[str, str]], schema: type[T]
    ) -> T:
        """Complete using google-genai SDK."""
        # Combine messages into a single prompt for Gemini
        prompt_parts = []
        for msg in messages:
            if msg["role"] == "system":
                prompt_parts.append(f"System: {msg['content']}")
            else:
                prompt_parts.append(msg["content"])
        full_prompt = "\n\n".join(prompt_parts)

        schema_json = schema.model_json_schema()

        for attempt in range(2):
            try:
                response = await self._client.aio.models.generate_content(
                    model=self.config.model,
                    contents=full_prompt,
                    config={
                        "temperature": self.config.temperature,
                        "response_mime_type": "application/json",
                        "response_schema": schema_json,
                    },
                )
                content = response.text
                if content:
                    return schema.model_validate_json(content)
            except Exception as e:
                if attempt == 0:
                    logger.debug("Gemini structured output failed, retrying: %s", e)
                    continue
                raise

        raise ValueError("Failed to get valid JSON from Gemini")


class FakeProvider(LLMProvider):
    """Fake provider for testing — returns predefined responses."""

    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self.responses = responses or {}
        self.call_count = 0

    def get_model_id(self) -> str:
        return "fake:test-model"

    async def complete_json(
        self, role: str, messages: list[dict[str, str]], schema: type[T]
    ) -> T:
        """Return a canned response or default instance."""
        self.call_count += 1
        key = f"{role}:{self.call_count}"
        if key in self.responses:
            return schema.model_validate(self.responses[key])

        # Return a default "finish" action for planner role
        if "planner" in role.lower() or "action" in role.lower():
            return schema.model_validate({"action": "finish", "reason": "Fake provider: finishing"})
        return schema.model_construct()  # Empty instance


class LLMClient:
    """
    High-level LLM client with fallback chain.
    Tries providers in order: primary -> fallback_1 -> fallback_2.
    """

    def __init__(self, config: LLMConfig) -> None:
        self.config = config
        self._providers: list[LLMProvider] = []
        self._init_providers()
        self._failure_counts: dict[str, int] = {}
        self._benched_until: dict[str, float] = {}

    def _init_providers(self) -> None:
        """Initialize providers from config."""
        for provider_config in [
            self.config.planner,
            self.config.fallback_1,
            self.config.fallback_2,
        ]:
            if provider_config is None:
                continue
            if provider_config.provider == "openai_compat":
                self._providers.append(OpenAICompatibleProvider(provider_config))
            elif provider_config.provider == "gemini":
                self._providers.append(GeminiProvider(provider_config))

    async def complete_json(
        self, role: str, messages: list[dict[str, str]], schema: type[T]
    ) -> tuple[T, str]:
        """
        Complete with fallback chain.
        Returns (result, provider_model_id).
        """
        last_error = None

        for provider in self._providers:
            model_id = provider.get_model_id()

            # Check if provider is benched
            if model_id in self._benched_until:
                if time.time() < self._benched_until[model_id]:
                    logger.debug("Provider %s benched, skipping", model_id)
                    continue
                else:
                    del self._benched_until[model_id]
                    self._failure_counts[model_id] = 0

            try:
                logger.info("LLM call: role=%s provider=%s", role, model_id)
                result = await provider.complete_json(role, messages, schema)
                self._failure_counts[model_id] = 0
                return result, model_id
            except Exception as e:
                last_error = e
                logger.warning("Provider %s failed: %s", model_id, e)
                self._failure_counts[model_id] = self._failure_counts.get(model_id, 0) + 1

                # Bench provider after 3 consecutive failures
                if self._failure_counts[model_id] >= 3:
                    self._benched_until[model_id] = time.time() + 300  # 5 minutes
                    logger.warning("Provider %s benched for 5 minutes", model_id)

        raise RuntimeError(f"All LLM providers failed. Last error: {last_error}")

    def get_active_provider(self) -> str:
        """Get the model ID of the first available provider."""
        for provider in self._providers:
            model_id = provider.get_model_id()
            if model_id not in self._benched_until or time.time() >= self._benched_until[model_id]:
                return model_id
        return "none"