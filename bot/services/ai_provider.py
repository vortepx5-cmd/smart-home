from abc import ABC, abstractmethod
from typing import Optional

import anthropic
from openai import AsyncOpenAI

from bot.config import AppConfig


class AIProvider(ABC):
    @abstractmethod
    async def generate_text(self, system_prompt: str, user_prompt: str) -> str: ...

    @property
    @abstractmethod
    def name(self) -> str: ...


class ClaudeProvider(AIProvider):
    def __init__(self, api_key: str, model: str, max_tokens: int):
        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens

    @property
    def name(self) -> str:
        return "claude"

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        message = await self._client.messages.create(
            model=self._model,
            max_tokens=self._max_tokens,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return message.content[0].text


class ChatGPTProvider(AIProvider):
    def __init__(self, api_key: str, model: str, max_tokens: int):
        self._client = AsyncOpenAI(api_key=api_key)
        self._model = model
        self._max_tokens = max_tokens

    @property
    def name(self) -> str:
        return "chatgpt"

    async def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        response = await self._client.chat.completions.create(
            model=self._model,
            max_tokens=self._max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content


class ProviderFactory:
    def __init__(self, config: AppConfig):
        self._config = config
        self._providers: dict[str, AIProvider] = {}

    def get(self, provider_name: Optional[str] = None) -> AIProvider:
        name = (provider_name or self._config.default_provider).lower()
        if name not in self._providers:
            self._providers[name] = self._build(name)
        return self._providers[name]

    def _build(self, name: str) -> AIProvider:
        if name == "claude":
            return ClaudeProvider(
                api_key=self._config.claude.api_key,
                model=self._config.claude.model,
                max_tokens=self._config.claude.max_tokens,
            )
        if name == "chatgpt":
            return ChatGPTProvider(
                api_key=self._config.chatgpt.api_key,
                model=self._config.chatgpt.model,
                max_tokens=self._config.chatgpt.max_tokens,
            )
        raise ValueError(f"Unknown AI provider: {name}")

    def refresh(self, name: str, api_key: str) -> None:
        """Rebuild provider with a new API key (called after key update)."""
        cfg = self._config
        if name == "claude":
            cfg.claude.api_key = api_key
        elif name == "chatgpt":
            cfg.chatgpt.api_key = api_key
        self._providers.pop(name, None)
